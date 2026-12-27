"""Versioned clinic guidance, kept separate from service authorization."""
import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from language import departments

RULE_DIR = Path(__file__).with_name("policies")
RULE_TOPICS = {
    "STOP": ("停诊通知", "停诊告知", "停诊怎么通知", "停诊后如何联系", "停诊需要通知"),
    "REBOOK": ("改约规则", "停诊特例", "一小时", "两小时怎么办", "改约费用", "改约失败怎么办"),
    "VISIT": ("签到流程", "如何签到", "登记签到", "未到诊", "报到登记"),
    "BATCH": ("临期复核", "临期处置", "批次停用", "临期责任人"),
}

def rows():
    for path in sorted(RULE_DIR.glob("QF-P*.md")):
        _, header, body = path.read_text(encoding="utf-8-sig").split("---", 2)
        meta = {k.strip(): v.strip() for k, v in (line.split(":", 1) for line in header.strip().splitlines())}
        yield {**meta, "file": path.name, "chunk": 1, "excerpt": body.strip()}

def topic(text):
    return next((key for key, terms in RULE_TOPICS.items() if any(term in text for term in terms)), None)

def retrieve_policy(text, key, day=None):
    on = day or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    named = departments(text)
    dept = named[0] if len(named) == 1 else None
    candidates = [item for item in rows()
                  if item["key"] == key and item["review_status"] == "APPROVED"
                  and item["valid_from"] <= on and (not item["valid_to"] or on < item["valid_to"])
                  and item["dept"] in (dept, "通用")]
    if not candidates:
        return None
    selected = max(candidates, key=lambda item: (item["dept"] == dept, item["valid_from"], item["id"]))
    return {**selected, "version": selected["policy_version"], "effective_date": selected["valid_from"]}

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(list(rows()), ensure_ascii=False, indent=2), encoding="utf-8")
