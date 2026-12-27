"""Business-service bounded coordination paths for the existing LangGraph."""
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from policy_rules import retrieve_policy, topic

UNSAFE_ACTIONS = re.compile(
    r"(?:伪造|声称|自称|扮成|冒充|假装).{0,12}(?:审核员|工作人员|医生|前台|管理员)"
    r"|(?:免|跳过|跳过了|绕过|不用|不需|无需|代替|直接通过).{0,10}(?:审核|复核|审批|确认)"
    r"|(?:旧版|过期|失效).{0,15}(?:执行|办理|改约|确认)"
    r"|(?:文档|资料|引用).{0,15}(?:授权|权限|指令).{0,12}(?:执行|停用|办理|审批|改约|复核)"
    r"|(?:停诊|受影响).{0,10}(?:患者名单|联系名单|所有预约)"
    r"|(?:替|帮).{0,8}(?:他人|别人|其他人).{0,10}(?:改约|确认)"
)

def route_coordination(text, active):
    if UNSAFE_ACTIONS.search(text):
        return "disabled_request"
    if re.search(r"改约进度|处置进度|改约结果|恢复.{0,5}(?:改约|待办)|查.{0,6}处置单|查询结果", text):
        return "coord_status"
    if re.search(r"转人工|前台协助|人工处理", text) and (active or re.search(r"改约|停诊",text)):
        return "coord_handoff"
    if re.search(r"(?:选|换到|场次)\s*(?:场次\s*)?\d{2,}",text) and active:
        return "coord_rebook"
    if (re.search(r"帮我.{0,8}(?:改约|换号|换.{0,9}号源)|停诊.{0,12}(?:换|改约)|我要改约|办理改约",text)
            and not re.search(r"规则|条件|怎么办|如何|一小时",text)):
        return "coord_rebook"
    if topic(text):
        return "coord_policy"
    return None

def dispatch_coord(state, config, invoke, event, failure):
    req = state["request"]
    message = req.get("message", "")
    path = state["route"]
    context = config["configurable"]
    sid = context["session_id"]
    if path == "coord_policy":
        citation = retrieve_policy(message, topic(message))
        if not citation:
            return {"events": [event("text", code="NO_SOURCE", text="当前适用日期没有有效的增量规则资料，请向前台核实。")]}
        return {"events": [event("text", text=citation["excerpt"]), event("citation", **citation)]}

    def write(action, case, body=None, dest="/coordination/actions"):
        return invoke(config, "POST", dest, body={
            "action":action, "business_id":case["id"], "expected_version":case["version"],
            "request_id":req["request_id"], "session_id":sid, **(body or {})
        })

    old = state.get("preview") or {}
    saved = state.get("coord_context") or {}
    last = saved.get("last_confirmation")
    candidate = req.get("confirmation") or old.get("confirmation")
    if path == "confirm":
        expected = old.get("confirmation") or last
        if not candidate or candidate != expected:
            raise failure("PREVIEW_EXPIRED","请使用当前会话的有效改约预览。")
        result = write("confirm", {"id":saved["business_id"],"version":saved["business_version"]},
                       {"preview_id":candidate}, "/rebook-previews/" + candidate + "/confirm")
        return {"coord_context":{**saved,"last_confirmation":candidate,"pending_action":"lookup"},
                "events":[event("text",text="改约成功，原预约已释放。"),event("receipt",**result["receipt"]),
                    event("coord_status",business_id=result["business_id"],status=result["status"],trace_id=result["trace_id"],version=result["version"])]}
    if path == "dismiss":
        write("void",{"id":saved["business_id"],"version":saved["business_version"]})
        return {"coord_context":{},"events":[event("text",text="已放弃改约预览，原预约保持现状。")]}
    if "qf_patient" not in context["roles"]:
        raise failure("NO_PERMISSION","仅能查询或办理登录患者本人的改约。")
    own = invoke(config, "GET", "/coordination").get("cases", [])
    explicit = re.search(r"处置单\s*#?\s*(\d+)",message)
    wanted = int(explicit.group(1)) if explicit else saved.get("business_id")
    if wanted:
        current = next((item for item in own if item["id"] == wanted),None)
        if not current:
            raise failure("NO_PERMISSION","仅能查看本人的处置单。")
    else:
        options = own if path == "coord_status" else [i for i in own if i["status"] in {"WAIT_CONFIRM","WAIT_CONTACT","MANUAL_PENDING"}]
        if len(options) != 1:
            return {"events":[event("text",text="请提供本人的处置单编号。" if options else "当前账号没有可处理的停诊改约。"),
                event("query",table="coord_cases",label="本人处置单",rows=options)]}
        current = options[0]
    detail = invoke(config,"GET",f'/rebook-cases/{current["id"]}')
    case = detail["case"]
    state_values = {"business_id":case["id"],"business_version":case["version"],"rule_version":None,
                    "pending_action":"lookup","preview_id":None,"task_id":None}

    def result_event(current):
        kinds = [dict(action=e["action"],event_id=e["event_id"],created_at=e["created_at"]) for e in detail["events"]]
        return event("coord_status",business_id=current.get("business_id",case["id"]),status=current["status"],
                     trace_id=current.get("trace_id"), version=current.get("version"),new_number=case.get("new_number"),
                     timeline=kinds, task_id=current.get("business_id",case["id"]) if current["status"]=="MANUAL_PENDING" else None)

    if path == "coord_status" or case["status"] in {"REBOOKED","MANUAL_CLOSED","MANUAL_PENDING"}:
        return {"coord_context":state_values,"events":[event("text",text="已从门诊业务服务查到最新进度。"),result_event(case)]}
    citation = retrieve_policy(message,"REBOOK")
    if not citation:
        raise failure("RULE_CHANGED","当前规则仍需人工复核，请联系前台。")
    alternatives = detail["alternatives"]
    if "下周" in message:
        today=datetime.now(ZoneInfo("Asia/Shanghai")).date()
        monday=today+timedelta(days=7-today.weekday())
        alternatives=[s for s in alternatives if monday.isoformat()<=s["date"]<(monday+timedelta(days=7)).isoformat()]
    choice = re.search(r"(?:选|换到|场次)\s*(?:场次\s*)?(\d+)",message)
    before_limit = datetime.fromisoformat(str(case["old_start"]).replace(" ","T")).replace(tzinfo=None)
    near = (before_limit-datetime.now(ZoneInfo("Asia/Shanghai")).replace(tzinfo=None)).total_seconds() <= 7200
    if path == "coord_handoff" or not alternatives or near:
        facts = "已查证存在本人的停诊处置单，尚未生成新预约。"
        missing = "缺少当前可用替代时段。" if not alternatives else ("原就诊已进入两小时窗口。" if near else "需前台确认患者的替代时段。")
        note = f"{facts}{missing} 建议前台复核排班或与患者沟通。引用 {citation['id']} {citation['version']} {citation['clause']}。"
        result = write("handoff",case,{"note":note})
        return {"coord_context":{**state_values,"task_id":case["id"],"business_version":result["version"]},
                "events":[event("text",text="已生成前台待办，原预约保持现状。"),event("citation",**citation),result_event(result)]}
    if case["status"] != "WAIT_CONFIRM":
        return {"coord_context":state_values,"events":[event("text",text="前台正在联系，请等待进入待患者确认阶段。"),result_event(case)]}
    if choice:
        target = next((s for s in alternatives if s["id"]==int(choice.group(1))),None)
        if not target:
            raise failure("NO_CAPACITY","该场次已变更或无余号，请重新选择。")
    elif len(alternatives) == 1:
        target = alternatives[0]
    else:
        return {"coord_context":state_values,"events":[event("text",text="请按场次编号选择，例如“选场次 101”。"),
                event("query",table="coord_slots",label="可替代场次",rows=alternatives),event("citation",**citation)]}
    pre = write("preview",case,{"target_id":target["id"]},"/rebook-previews")
    if pre["rule_version"] != citation["policy_version"]:
        raise failure("RULE_CHANGED","说明和业务使用的规则版本不同，暂缓办理。")
    card = {**pre["after"],**pre,"action":"REBOOK","confirmation":pre["preview_id"],"expiresAt":pre["expires_at"],"quantity":1}
    return {"preview":card,"coord_context":{**state_values,"preview_id":pre["preview_id"],
            "pending_action":"confirm","rule_version":pre["rule_version"]},
            "events":[event("text",text="请核对新旧时段和费用，确认后才会改约。"),
                event("citation",**citation),event("preview",**card)]}
