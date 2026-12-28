"""Private FastAPI service reached through the authenticated RuoYi gateway."""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import threading
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, model_validator

import deepseek_qa
from workflow import BRIDGE, ZH, checked_events, event, make_graph, redact

LOG = logging.getLogger("qf.agent")
STORAGE = Path(os.getenv("QF_AGENT_DATA", Path(__file__).resolve().parents[2] / ".runtime" / "agent"))
SESSION = r"^[A-Za-z0-9_-]{8,64}$"
LOCKS = [threading.Lock() for _ in range(32)]
SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
  user_id INTEGER NOT NULL, session TEXT NOT NULL, request_id TEXT NOT NULL,
  message TEXT NOT NULL, trace TEXT NOT NULL, event_json TEXT NOT NULL, created_at TEXT NOT NULL,
  PRIMARY KEY(user_id,session,request_id)
);
CREATE TABLE IF NOT EXISTS audit (
  trace TEXT PRIMARY KEY, subject TEXT NOT NULL, intent TEXT NOT NULL, events TEXT NOT NULL,
  codes TEXT NOT NULL, sources TEXT NOT NULL, tools TEXT NOT NULL, created_at TEXT NOT NULL
);
"""


@contextmanager
def database():
    connection = sqlite3.connect(STORAGE / "conversation.sqlite", timeout=8)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


@asynccontextmanager
async def lifespan(app):
    if len(BRIDGE) < 32:
        raise RuntimeError("QF_BRIDGE_SECRET must contain at least 32 characters")
    STORAGE.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    with SqliteSaver.from_conn_string(str(STORAGE / "checkpoints.sqlite")) as checkpoint:
        app.state.graph = make_graph(checkpoint)
        yield


app = FastAPI(title="青枫门诊 Agent", version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    sessionId: str = Field(pattern=SESSION)
    requestId: str = Field(pattern=SESSION)
    action: Literal["message", "confirm", "dismiss"] = "message"
    message: str = Field(default="", max_length=400)
    shareWithDeepSeek: bool = Field(default=False, strict=True)
    confirmation: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "message" and (not self.message or self.confirmation):
            raise ValueError("message required and confirmation only allowed in button actions")
        if self.action in {"confirm", "dismiss"} and (not self.confirmation or self.message):
            raise ValueError("confirmation required and message must be empty")
        if self.shareWithDeepSeek and self.action != "message":
            raise ValueError("only a message can authorize DeepSeek")
        return self


def trusted(x_clinic_bridge: str = Header(), x_clinic_user: int = Header(),
            x_clinic_roles: str = Header(), authorization: str = Header()):
    if not BRIDGE or not hmac.compare_digest(x_clinic_bridge, BRIDGE) or x_clinic_user <= 0:
        raise HTTPException(status_code=403, detail="Gateway authorization required")
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=403, detail="Login required")
    return {"user": x_clinic_user, "roles": tuple(x_clinic_roles.split(",")), "authorization": authorization}


def fingerprint(kind, value):
    return hmac.new(BRIDGE.encode(), f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:20]


def config(turn, identity):
    return {"configurable": {"thread_id": f"{identity['user']}:{turn}",
        "session_id": turn, "roles": identity["roles"], "auth_context": {"token": identity["authorization"]}}}


def run_turn(turn, identity):
    user, sid, rid = identity["user"], turn.sessionId, turn.requestId
    trace = fingerprint("trace", f"{user}:{sid}:{rid}")
    graph = app.state.graph
    settings = config(sid, identity)
    request = {"action": turn.action, "message": redact(turn.message), "confirmation": turn.confirmation,
               "share_with_deepseek": turn.shareWithDeepSeek, "request_id": rid, "trace_id":trace}
    with LOCKS[hash((user, sid)) % len(LOCKS)], database() as db:
        cached = db.execute("SELECT event_json FROM turns WHERE user_id=? AND session=? AND request_id=?",
                            (user, sid, rid)).fetchone()
        if cached:
            return json.loads(cached["event_json"])
        state = graph.get_state(settings)
        pending = state.values.get("preview")
        if turn.action == "dismiss" and (not pending or not hmac.compare_digest(turn.confirmation, pending["confirmation"])):
            records = [event("error", code="CONFIRMATION_INVALID", text="此预览已经失效。")]
            intent, route_name = "dismiss", "dismiss"
        else:
            value = Command(resume=request) if state.next else {"request": request, "events": []}
            result = graph.invoke(value, config=settings)
            records = list(checked_events(result.get("events", [])))
            intent, route_name = result.get("intent", "unknown"), result.get("route", "unknown")
        records.insert(0, event("meta", trace=trace, intent=intent, route=route_name, sessionId=sid))
        types = [e["type"] for e in records]
        codes = [e["data"]["code"] for e in records if "code" in e["data"]]
        sources = [e["data"]["id"] for e in records if e["type"] == "citation"]
        tools = [e["data"]["table"] for e in records if e["type"] == "query"]
        tools += [e["data"]["action"] + "_PREVIEW" for e in records if e["type"] == "preview"]
        tools += [e["data"]["status"] + "_RECEIPT" for e in records if e["type"] == "receipt"]
        tools += [tool for e in records if e["type"] == "collaboration" for tool in e["data"]["tools"]]
        saved_at = datetime.now(ZH).isoformat(timespec="seconds")
        message = request["message"] or ("确认办理" if turn.action == "confirm" else "放弃办理")
        # Keep trace/citations, never serve a stale authorization-dependent card on replay or reload.
        saved = records
        if route_name == "fulfillment" and any(e["data"].get("lookup") for e in records):
            saved = [records[0], event("text",code="RECHECK_REQUIRED",text="履约权限和进度可能变化，请重新输入业务号核对。")]
        db.execute("INSERT INTO turns VALUES (?,?,?,?,?,?,?)",
                   (user, sid, rid, message, trace, json.dumps(saved, ensure_ascii=False), saved_at))
        db.execute("INSERT INTO audit VALUES (?,?,?,?,?,?,?,?)",
                   (trace, fingerprint("user", user), intent, ",".join(types), ",".join(codes),
                    ",".join(sources), ",".join(tools), saved_at))
        return records


def sse(kind, data):
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


@app.get("/healthz")
def health():
    return {"state": "ok", "version": "2.0.0",
            "knowledge_model": deepseek_qa.MODEL if deepseek_qa.configured() else "local"}


@app.post("/chat")
def chat(turn: Turn, identity: dict = Depends(trusted)):
    async def stream():
        yield ": connected\n\n"
        task = asyncio.create_task(asyncio.to_thread(run_turn, turn, identity))
        try:
            while not task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(task), 5)
                except TimeoutError:
                    yield ": heartbeat\n\n"
            records = task.result()
            for item in records:
                if item["type"] == "text":
                    text = item["data"]["text"]
                    for offset in range(0, len(text), 24):
                        yield sse("delta", {"text": text[offset:offset+24]})
                yield sse(item["type"], item["data"])
        except Exception:
            LOG.exception("Conversation turn failed")
            yield sse("error", {"code":"AGENT_ERROR", "text":"本轮处理失败，请重试并核对本人预约。"})
        yield sse("done", {"requestId": turn.requestId})
    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/sessions/{sid}")
def history(sid: str, identity: dict = Depends(trusted)):
    from re import fullmatch
    if not fullmatch(SESSION, sid):
        raise HTTPException(status_code=400, detail="Invalid session")
    with LOCKS[hash((identity["user"], sid)) % len(LOCKS)], database() as db:
        rows = db.execute("""
            SELECT request_id,message,event_json,created_at FROM turns WHERE user_id=? AND session=?
            ORDER BY rowid DESC LIMIT 30
            """, (identity["user"], sid)).fetchall()
        turns = []
        for row in reversed(rows):
            records = json.loads(row["event_json"])
            for record in records:
                record["data"].pop("confirmation", None)
            turns.append({"requestId":row["request_id"], "message":row["message"], "events":records, "createdAt":row["created_at"]})
        state = app.state.graph.get_state(config(sid, identity))
        pending = state.values.get("preview")
        if pending and datetime.fromisoformat(pending["expiresAt"]) <= datetime.now(ZH):
            pending = None
        return {"turns":turns, "pending":pending}


@app.get("/audit")
def audit(identity: dict = Depends(trusted)):
    if "admin" not in identity["roles"]:
        raise HTTPException(status_code=403, detail="Administrator required")
    with database() as db:
        return [dict(row) for row in db.execute("SELECT * FROM audit ORDER BY rowid DESC LIMIT 100")]
