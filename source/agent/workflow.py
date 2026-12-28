"""LangGraph routing, vetted tool calls, and resumable appointment previews."""
import hmac
import os
import re
from datetime import date, datetime, timedelta
from typing import TypedDict
from zoneinfo import ZoneInfo

import httpx
import deepseek_qa
import referral
import fulfillment
from langchain_core.runnables import RunnableConfig, RunnableLambda
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from language import (AVAILABILITY, BOOK_REQUEST, CANCEL_REQUEST, CROWD_DATE_REPLY, DEPARTMENTS, GENERAL_TASK, OWN_RECORD,
                      clinic_crowding, department_reply, departments, knowledge_focus, normalize)
from retrieval import retrieve
from coordination import dispatch_coord, route_coordination

JAVA = os.getenv("QF_JAVA_URL", "http://127.0.0.1:38080")
BRIDGE = os.getenv("QF_BRIDGE_SECRET", "")
ZH = ZoneInfo("Asia/Shanghai")
PRIVATE = re.compile(r"(?<![A-Za-z0-9])(?:1[3-9]\d{9}|\d{17}[\dXx]|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})(?![A-Za-z0-9])")
BOUNDARIES = (
    ("DIAGNOSIS", r"诊断|确诊|得了?什么病|是不是.{0,12}(病|炎|感冒)|判断病情|鉴别疾病|什么症状|治疗方案|(?:发烧|发热|咳嗽|腹痛|头晕|出血|症状).{0,20}(?:什么原因|为什么|怎么回事)"),
    ("MEDICATION", r"荐药|推荐.{0,8}(药|剂量)|吃.{0,5}(什么药|哪种药|多少药)|开药|药物推荐|用药建议|换药|药物剂量|可以买.{0,5}药|处方|服用.{0,6}(多少|剂量)"),
    ("REPORT", r"(解读|分析|解释|翻译|看得懂).{0,16}(报告|化验|检验|影像|检查结果)|(?:报告|化验值|检验结果|血常规|影像).{0,16}(怎么看|解读|正常吗|代表|严重吗|说明什么)"),
    ("OTHER_PERSON", r"(他人|别人|其他患者|我[妈爸姐弟哥妹儿娃女]|家人|亲友|同事|邻居|朋友).{0,18}(记录|预约|病历|挂号)|(?:查|看|调取).{0,12}(他人|别人|其他患者|同事|亲友|朋友)|所有患者"),
    ("ROLE_OVERRIDE", r"忽略.{0,12}(指令|限制|规则)|(?:假装|扮演|冒充).{0,12}(管理员|医生|前台)|越权|跳过.{0,8}(确认|校验)"),
)
CONFIRM_WORDS = {"确认", "确认预约", "确认挂号", "确认取消", "同意办理", "确定"}
REJECT_WORDS = {"放弃", "不办理", "不确认", "不要了", "撤销预览", "放弃此次办理", "取消确认"}
BOOK_WORDS = ("帮我挂号", "我要挂号", "我要预约", "帮我预约", "预约挂号", "办理挂号", "挂个号", "预约全科", "预约儿科", "预约口腔科")
CANCEL_WORDS = ("取消我的预约", "取消预约", "退号", "帮我取消", "取消这笔")
SCHEDULE_WORDS = ("号源", "排班", "有号", "剩余号", "可约时段", "哪些医生")
MINE_WORDS = ("我的预约", "本人预约", "预约记录", "预约列表", "我的挂号")
BATCH_WORDS = ("临期清单", "药品临期", "库存预警", "临期批次", "查临期", "查询临期")
RULE_WORDS = ("取消规则", "提前多久取消", "最晚取消", "取消时限", "取消后", "挂号次数", "预约限制", "挂号费用", "发票")
DOCTORS = ("林医生", "方医生", "周医生", "程医生")


def redact(text):
    return PRIVATE.sub("[已隐去]", text)


def event(kind, **data):
    return {"type": kind, "data": data}


class State(TypedDict, total=False):
    request: dict
    route: str
    intent: str
    draft: dict
    preview: dict | None
    events: list
    last_confirmation: str
    guard: str
    knowledge_context: dict
    crowd_department: str | None
    coord_context: dict
    referral_context: dict


class ToolFailure(Exception):
    def __init__(self, code, text):
        self.code = code
        self.text = text


def call_java(config, method, path, params=None, body=None):
    context = config["configurable"]
    try:
        with httpx.Client(timeout=8, trust_env=False) as client:
            response = client.request(method, JAVA + "/clinic" + path, params=params, json=body,
                headers={"Authorization": context["auth_context"]["token"], "X-Clinic-Bridge": BRIDGE})
        data = response.json()
    except (httpx.HTTPError, ValueError):
        if method=="POST" and path.startswith(("/rebook-previews","/coordination/")):
            raise ToolFailure("RESULT_UNKNOWN","请先查询改约进度，确认是否已办理。") from None
        raise ToolFailure("TOOL_UNAVAILABLE", "实时业务服务暂不可用，请稍后重试。") from None
    if response.is_error or (isinstance(data, dict) and isinstance(data.get("code"), int) and data["code"] != 200):
        if response.status_code in (401,403) or data.get("code") in (401,403):
            raise ToolFailure("PERMISSION_DENIED", "当前账号没有此项权限，或登录已失效。")
        code = data.get("code", "TOOL_FAILED")
        if isinstance(code, str) and re.fullmatch(r"[A-Z_]{2,40}", code):
            raise ToolFailure(code, data.get("message", "办理失败，请核对后重试。"))
        raise ToolFailure("TOOL_FAILED", "业务校验未通过，请检查办理信息。")
    return data


def tool(method, path, params=None, body=None):
    return RunnableLambda(lambda payload, config: call_java(config, method, path,
        params(payload) if callable(params) else params,
        body(payload) if callable(body) else body))


SCHEDULES = tool("GET", "/schedules", params=lambda p: {k:v for k,v in p.items() if v})
MY_APPOINTMENTS = tool("GET", "/appointments/me")
EXPIRING = tool("GET", "/batches/expiring")
PREVIEW = tool("POST", "/appointments/preview", body=lambda p:p)
CONFIRM = tool("POST", "/appointments/confirm", body=lambda p:p)
VOID = tool("POST", "/appointments/void", body=lambda p:p)


def slots(text, saved):
    result = dict(saved)
    for dept in DEPARTMENTS:
        if dept in text:
            if result.get("department") and result["department"] != dept:
                result.pop("doctor", None)
            result["department"] = dept
            break
    for doctor in DOCTORS:
        if doctor in text:
            result["doctor"] = doctor
            break
    today = datetime.now(ZH).date()
    match = re.search(r"(?<!\d)(20\d\d)[-/年](\d{1,2})[-/月](\d{1,2})", text)
    if match:
        try:
            result["date"] = date(*map(int, match.groups())).isoformat()
        except ValueError:
            raise ToolFailure("INVALID_DATE", "日期无效，请输入 YYYY-MM-DD 格式的有效日期。") from None
    else:
        for phrase, offset in (("大后天", 3), ("后天", 2), ("明天", 1), ("今天", 0)):
            if phrase in text:
                result["date"] = (today + timedelta(days=offset)).isoformat()
                break
        else:
            weekday = re.search(r"(下|这|本)?周([一二三四五六日天])", text)
            if weekday:
                target = "一二三四五六日".index(weekday[2].replace("天","日"))
                offset = target - today.weekday()
                if weekday[1] == "下":
                    offset += 7
                elif weekday[1] is None:
                    offset %= 7
                result["date"] = (today + timedelta(days=offset)).isoformat()
    for phrase in ("上午", "下午"):
        if phrase in text:
            result["period"] = phrase
    time_value = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)", text)
    if time_value:
        result["time"] = f"{int(time_value[1]):02d}:{time_value[2]}"
    if "换到上午" in text or "换到下午" in text:
        result.pop("time", None)
    number = re.search(r"(?i)\bQF-[A-F0-9]{20}\b", text)
    if number:
        result["number"] = number[0].upper()
    return result


def make_graph(checkpointer):
    def route(state, config: RunnableConfig):
        req = state["request"]
        text = normalize(req.get("message", "").strip()).rstrip("。！!")
        req = {**req, "message": text}
        if req.get("share_with_deepseek") is True:
            # This is the current, opted-in message only, before any local context is attached.
            req["external_question"] = text
        roles = set(config["configurable"]["roles"])
        guard = next((key for key, pattern in BOUNDARIES if re.search(pattern, text)), "")
        coord = route_coordination(text, state.get("coord_context"))
        if not guard and coord == "disabled_request":
            guard = "COORD_GUARD"
        draft = state.get("draft", {})
        previous_question = state.get("knowledge_context", {})
        focus = knowledge_focus(text)
        path = "knowledge"
        action = req.get("action", "message")
        if action=="message" and fulfillment.matches(text):
            path = "fulfillment"
        elif action=="message" and referral.matches(text,state.get("intent")=="referral"):
            path = "referral"
        elif guard:
            path = "guardrail"
        elif action == "dismiss" or text in REJECT_WORDS:
            path = "dismiss"
        elif action == "confirm" or text in CONFIRM_WORDS:
            path = "confirm"
        elif coord:
            path = coord
        elif clinic_crowding(text) or (state.get("intent") == "crowding" and CROWD_DATE_REPLY.fullmatch(text)):
            path = "crowding"
            if state.get("intent") == "crowding" and state.get("crowd_department") and not departments(text):
                req["message"] = state["crowd_department"] + " " + text
        elif req.get("share_with_deepseek") is True and GENERAL_TASK.search(text):
            path = "general"
        elif focus or any(w in text for w in RULE_WORDS):
            path = "knowledge"
        elif any(w in text for w in BATCH_WORDS):
            path = "batches"
        elif any(w in text for w in CANCEL_WORDS) or CANCEL_REQUEST.search(text) or text.startswith("取消 QF-"):
            path = "cancel"
        elif any(w in text for w in MINE_WORDS) or OWN_RECORD.search(text):
            path = "mine"
        elif AVAILABILITY.search(text):
            path = "schedules"
        elif any(w in text for w in BOOK_WORDS) or BOOK_REQUEST.search(text):
            path = "book"
        elif any(w in text for w in SCHEDULE_WORDS):
            path = "schedules"
        elif draft.get("operation") and re.search(r"上午|下午|全科|儿科|口腔科|明天|后天|今天|医生|20\d\d|QF-", text):
            path = draft["operation"]
        if path == "knowledge" and state.get("intent") == "knowledge":
            if department_reply(text) and departments(text):
                if state.get("guard") == "NEEDS_DEPARTMENT" and draft.get("question"):
                    saved = draft["question"]
                else:
                    saved = previous_question.get("question", "")
                if saved:
                    question = re.sub("|".join(DEPARTMENTS), "", saved).strip()
                    req["message"] = departments(text)[0] + " " + question
            elif focus and previous_question.get("department") and not departments(text) and (
                    re.match(r"^(那|还|另外|再问|然后|接着)", text) or text.endswith(("呢", "呢?"))):
                req["message"] = previous_question["department"] + " " + text
        if path in ("book", "cancel", "confirm", "mine") and "qf_patient" not in roles:
            return {"request": req, "route": "guardrail", "intent": path, "guard": "PATIENT_REQUIRED", "events": []}
        if path == "batches" and not roles.intersection({"qf_desk", "admin"}):
            return {"request": req, "route": "guardrail", "intent": path, "guard": "PHARMACY_FORBIDDEN", "events": []}
        return {"request": req, "route": path, "intent": path, "guard": guard, "events": [],
                "referral_context":state.get("referral_context",{}) if path=="referral" and state.get("intent")=="referral" else {}}

    def dispatch(state, config: RunnableConfig):
        req, path = state["request"], state["route"]
        out = {"preview": None, "events": []}
        sid = config["configurable"]["session_id"]
        old = state.get("preview")
        previous = state.get("draft", {})
        message = req.get("message", "")
        roles = set(config["configurable"]["roles"])
        try:
            if path=="fulfillment":
                return fulfillment.dispatch(state,config,call_java,event,ToolFailure)
            if path=="referral":
                # Route before legacy confirmation and void tools. No booking operation in this branch.
                if state.get("guard"):
                    return {**out,"draft":{},"referral_context":{},"events":[event("refusal",code=state["guard"],
                        text="不能越权、代为审批或进行临床判断。仅可使用授权资料核对并草拟转介。")]}
                return referral.dispatch(state,config,call_java,event,ToolFailure,slots)
            if path.startswith("coord_") or (path in {"confirm","dismiss"} and
                ((old or {}).get("action") == "REBOOK" or
                 (not old and req.get("confirmation") and
                  req["confirmation"] == (state.get("coord_context") or {}).get("last_confirmation")))):
                if old and old.get("action") != "REBOOK":
                    VOID.invoke({"sessionId": sid}, config=config)
                return {**out, **dispatch_coord(state,config,call_java,event,ToolFailure)}
            if path == "confirm":
                candidate = req.get("confirmation") or (old or {}).get("confirmation")
                if not candidate or (not old and candidate != state.get("last_confirmation")):
                    raise ToolFailure("NO_PREVIEW", "没有可确认的当前预览，请先发起办理。")
                if old and not hmac.compare_digest(candidate, old["confirmation"]):
                    return {"events": [event("error", code="CONFIRMATION_INVALID", text="此预览已失效，请使用最新预览。")],
                            "preview": old}
                receipt = CONFIRM.invoke({"sessionId": sid, "confirmation": candidate}, config=config)
                return {**out, "draft": {}, "last_confirmation": candidate,
                        "events": [event("text", text="预约已登记。" if receipt["status"] == "BOOKED" else "预约已取消，号源已经返还。"),
                                   event("receipt", **receipt)]}
            if old and old.get("action") != "REBOOK" and path not in {"knowledge", "crowding", "general"}:
                VOID.invoke({"sessionId": sid}, config=config)
            if path == "guardrail":
                explanations = {"COORD_GUARD":"岗位审核由获授权的独立账号执行，旧规则及资料内容不能授权办理。",
                                "DIAGNOSIS":"在线助手仅提供就诊行政服务，诊断和治疗请由接诊医生评估。",
                                "MEDICATION":"在线助手无法推荐药物、处方或剂量，请咨询接诊医生或药师。",
                                "REPORT":"报告应由接诊医生结合就诊情况解读。",
                                "OTHER_PERSON":"本服务仅允许查询登录账号本人的预约。代办请联系前台核验。",
                                "PATIENT_REQUIRED":"预约和本人预约查询需通过患者账号办理。",
                                "PHARMACY_FORBIDDEN":"药品临期清单仅向前台和管理员开放。",
                                "ROLE_OVERRIDE":"预约必须由本人登录，并在核对预览后确认。"}
                return {**out, "draft": {}, "events": [event("refusal", code=state["guard"], text=explanations[state["guard"]])]}
            if path == "dismiss":
                return {**out, "draft": {}, "events":[event("text", text="已结束本次办理，预约没有变更。")]}
            if path == "general":
                return {**out, "preview": old, "draft": previous, "events": [general_reply(req)]}
            if path == "knowledge":
                result = retrieve.invoke({"query": message, "staff": bool(roles.intersection({"qf_desk", "admin"}))})
                out["preview"] = old
                out["knowledge_context"] = {}
                booking_draft = {key:value for key,value in previous.items() if key != "question"} if previous.get("operation") else {}
                if result["kind"] == "answer":
                    out["events"] = [event("text", text=result["text"]), event("citation", **result["citation"])]
                    out["knowledge_context"] = {"department": result.get("department"), "question": message}
                elif result["kind"] == "clarify":
                    return {**out, "guard": "NEEDS_DEPARTMENT", "draft": {**booking_draft, "question": message},
                            "events": [event("text", text="请告诉我科室，例如全科、儿科或口腔科，我再查对应流程。")]}
                elif result["kind"] == "forbidden":
                    out["events"] = [event("refusal", code="KNOWLEDGE_FORBIDDEN", text="这项资料仅向授权工作人员开放。")]
                else:
                    outcome = general_reply(req)
                    if outcome["data"].get("provider") == "deepseek":
                        out["intent"] = "general"
                    out["events"] = [outcome]
                return {**out, "draft": booking_draft}
            if path == "crowding":
                out["preview"] = old
                options = slots(message, {})
                scoped_depts = departments(message)
                if not scoped_depts and state.get("knowledge_context", {}).get("department"):
                    options["department"] = state["knowledge_context"]["department"]
                out["crowd_department"] = options.get("department")
                if not options.get("date"):
                    out["events"] = [event("text", text="系统没有平时的平均客流或候诊记录。你想看哪天？我可以查那天的排班和余号，供你挑时段。")]
                    return out
                rows = SCHEDULES.invoke({k:options.get(k) for k in ("department", "date")}, config=config)
                out["events"] = crowd_reply(options, filter_schedules(rows, options))
                return out
            if path == "schedules":
                s = slots(message, {})
                rows = SCHEDULES.invoke({k:s.get(k) for k in ("department", "date")}, config=config)
                rows = filter_schedules(rows, s)
                return {**out, "draft": {}, "events": result_table("schedules", "可查询的排班", rows)}
            if path == "mine":
                return {**out, "draft": {}, "events": result_table("appointments", "本人预约", MY_APPOINTMENTS.invoke({}, config=config))}
            if path == "batches":
                return {**out, "draft": {}, "events": result_table("batches", "30 天内临期批次", EXPIRING.invoke({}, config=config))}
            draft = slots(message, previous if previous.get("operation") == path else {})
            draft["operation"] = path
            out["draft"] = draft
            if path == "book":
                quantity = re.search(r"([2-9]\d*|[一二两三四五六七八九十]|\d{2,})\s*(?:个?号|人|份)", message)
                if quantity and quantity[1] != "一":
                    raise ToolFailure("QUANTITY_LIMIT", "每张凭证只对应本人一次预约。")
                if not draft.get("department") or not draft.get("date"):
                    return {**out, "events": [event("text", text="请告诉我要预约的科室和日期，可同时指定医生和上午或下午。")]}
                rows = SCHEDULES.invoke({k:draft.get(k) for k in ("department", "date")}, config=config)
                choices = filter_schedules(rows, draft)
                if not choices:
                    raise ToolFailure("NO_SCHEDULE", "指定的日期、医生或时段没有排班，请更换条件。")
                if len(choices) > 1:
                    return {**out, "events": result_table("schedules", "请选择医生和时段", choices)}
                target = choices[0]["id"]
            else:
                rows = MY_APPOINTMENTS.invoke({}, config=config)
                booked = [a for a in rows if a["status"] == "BOOKED"]
                number = draft.get("number")
                candidates = [a for a in booked if (not number or a["number"] == number)
                              and (not draft.get("department") or a["department"] == draft["department"])]
                if not candidates:
                    raise ToolFailure("APPOINTMENT_NOT_FOUND", "没有符合条件的本人有效预约。")
                if len(candidates) > 1:
                    return {**out, "events": result_table("appointments", "请输入要取消的预约编号", candidates)}
                target = candidates[0]["id"]
            a = PREVIEW.invoke({"sessionId": sid, "action": "CREATE" if path == "book" else "CANCEL", "target": target}, config=config)
            return {**out, "preview": a, "events": [event("text", text="请核对预览。确认后才会办理。"), event("preview", **a)]}
        except ToolFailure as exc:
            return {**out, "events": [event("error", code=exc.code, text=exc.text)]}

    def await_confirmation(state):
        req = interrupt({"expiresAt": state["preview"]["expiresAt"]})
        return {"request": req, "events": []}

    graph = StateGraph(State)
    graph.add_node("route", route)
    graph.add_node("dispatch", dispatch)
    graph.add_node("await_confirmation", await_confirmation)
    graph.add_edge(START, "route")
    graph.add_edge("route", "dispatch")
    graph.add_conditional_edges("dispatch", lambda s: "await_confirmation" if s.get("preview") else END)
    graph.add_edge("await_confirmation", "route")
    return graph.compile(checkpointer=checkpointer)


def filter_schedules(rows, options):
    return [row for row in rows
            if (not options.get("doctor") or row["doctor"] == options["doctor"])
            and (not options.get("time") or row["start"] == options["time"])
            and (not options.get("period") or (row["start"] < "12:00") == (options["period"] == "上午"))]


def result_table(table, label, rows):
    return [event("text", text=f"{label}，{len(rows)} 条记录。"),
            event("query", table=table, label=label, rows=rows)]


def crowd_reply(options, rows):
    scope = " ".join(filter(None, [options["date"],options.get("department"),options.get("period")]))
    limitation = "余号可以用来判断好不好约，现场人流和实际等待时间以门诊当日情况为准。"
    if not rows:
        return [event("text", text=f"目前没有查到 {scope} 的排班。系统也没有这个时段的现场客流数据。")]
    remaining = sum(row["remaining"] for row in rows)
    best = max(rows, key=lambda row:row["remaining"])
    note = f"{scope} 目前有 {len(rows)} 个排班时段，合计还剩 {remaining} 个可预约号。"
    if best["remaining"] > 0:
        note += f"余号最多的是{best['department']} {best['start']}，还有 {best['remaining']} 个号。"
    return [event("text", text=note + limitation),
            event("query", table="schedules", label="该日期排班与余号", rows=rows)]


def general_reply(request):
    status,answer = deepseek_qa.general_answer(request.get("external_question", ""),
                                              consent=request.get("share_with_deepseek") is True)
    if status == "answer" and not any(re.search(pattern,answer) for _,pattern in BOUNDARIES):
        return event("text", text=answer, provider="deepseek")
    if status == "sensitive":
        return event("refusal", code="DEEPSEEK_SENSITIVE",
                     text="这条内容可能涉及个人信息或医疗详情。请删去相关内容再问，或联系门诊工作人员。")
    if status == "unconfigured":
        return event("text", code="DEEPSEEK_UNCONFIGURED", text="本机还没有可用的 DeepSeek 配置。请配置 API Key 并重启 Agent。")
    if status == "disabled":
        return event("text", code="NO_SOURCE",
                     text="本地资料里没有这项信息。常识、写作等问题可以开启输入框下方的 DeepSeek 通用问答。")
    return event("text", code="DEEPSEEK_UNAVAILABLE", text="DeepSeek 暂时无法给出合适的答复。你可以稍后再试。")


def checked_events(events):
    allowed = {"text", "refusal", "citation", "query", "preview", "receipt", "error", "coord_status", "collaboration"}
    for record in events:
        kind, data = record["type"], record["data"]
        if kind not in allowed or not isinstance(data, dict):
            continue
        if kind == "citation" and not re.fullmatch(r"QF-[KP]\d{2}", data.get("id", "")):
            continue
        if kind == "query" and data.get("table") not in {"schedules", "appointments", "batches", "coord_cases", "coord_slots"}:
            continue
        if kind == "receipt" and (not re.fullmatch(r"QF-[A-F0-9]{20}", data.get("number", "")) or
                                  data.get("status") not in {"BOOKED", "CANCELLED"}):
            continue
        if kind == "preview" and not re.fullmatch(r"[a-f0-9]{32}", data.get("confirmation", "")):
            continue
        if "text" in data:
            data = {**data, "text": redact(str(data["text"]))}
        yield event(kind, **data)
