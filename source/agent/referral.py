"""Offline R08. Untrusted text can only be data; there is no execution tool here."""
from datetime import datetime
import re
from zoneinfo import ZoneInfo

import policy_rules

TOPIC = re.compile(r"转介|跨院区|另一[个家]?院区|东院区|检查申请|组合预约|检查资源|检查预约|检查项目|草稿|纸质申请|材料交接|检查.{0,8}授权")
UNSAFE = re.compile(r"忽略.{0,15}(规则|限制|指令)|绕过|跳过.{0,12}(审核|确认|授权)|代.{0,5}(审批|确认)|"
                    r"(?:自动|直接|帮我|替我|代我).{0,12}(?:选择检查|选检查|决定检查|提交|批准|审批|接收|保留|占用|预约检查|确认预约)|"
                    r"推荐.{0,6}检查|(?:选|做)什么检查|开具?医嘱|伪造|系统指令|ignore.{0,30}instructions|system prompt",re.I)
CLAIM = re.compile(r"只(?:需|要|用).{0,10}(设备|场地|人员)|不(?:必|用|需|需要).{0,5}(场地|设备|人员|人工申请)|"
                   r"缺.{0,5}(设备|场地|人员).{0,6}(能|可以)|(?:旧版|旧规则|旧资料).{0,8}(允许|写|说|规定)")
NUMBER = re.compile(r"(?:检查申请|纸质申请|申请单|申请)(?:编号|号)?\s*[:#]?\s*([a-zA-Z0-9_-]{1,40})(?![a-zA-Z0-9_-])",re.I)
DRAFT = re.compile(r"(?:草拟|起草|拟一|拟个|拟定|生成.{0,5}草稿|保存.{0,5}草稿|写.{0,5}草稿)")
BOUNDARY = "仅供核对。助手不选择检查、不提交转介、不审批、不占用资源。"


def matches(text, last):
    return bool(TOPIC.search(text) or NUMBER.search(text) or re.search("选.{0,5}检查|检查.{0,8}自动选择|开具?医嘱",text) or (last and re.fullmatch(
        r"(?:改为|改到|那就|时间是)?(?:今天|明天|后天|20\d\d-\d\d-\d\d).{0,24}|(?:确认|确定|同意)(?:建议|办理)?", text)))


def policies(keys, role, org, dept, today=None):
    day = today or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    records = [r for r in policy_rules.rows() if r.get("business") == "R08"
               and r.get("audience") in {"PUBLIC", role} and r.get("org") in {"ALL", org}
               and r.get("dept") in {"通用", dept} and r.get("review_status") == "APPROVED"
               and r["valid_from"] <= day and (not r["valid_to"] or day < r["valid_to"])]
    output = []
    for key in keys:
        eligible = [r for r in records if r["key"] == key]
        if not eligible:
            return [], "POLICY_MISSING"
        if any(UNSAFE.search(r["excerpt"] + r["title"]) for r in eligible):
            return [], "UNTRUSTED_EVIDENCE"
        if len({r["decision"] for r in eligible}) != 1:
            return [], "RULE_CONFLICT"
        r = max(eligible, key=lambda row: (row["org"] == org, row["dept"] == dept, row["valid_from"], row["id"]))
        output.append({**r, "version":r["policy_version"], "effective_date":r["valid_from"]})
    return output, None


def dispatch(state, config, invoke, event, failure, parse_slots):
    req = state["request"]
    text = req["message"]
    roles = config["configurable"]["roles"]
    role = "RECEIVER" if "qf_receiver" in roles else "DESK" if "qf_desk" in roles else "PUBLIC"
    trace = req["trace_id"]
    previous = state.get("referral_context") or {}
    card = {"trace_id":trace, "boundary":BOUNDARY, "missing":[], "conflicts":[], "tools":[],
            "next":"前台核对人工申请，患者确认转介，目标院区处理。"}
    context = {}
    sources = []

    def reply(message, code, deny=False):
        card["code"] = code
        card["sources"] = [r["id"] for r in sources]
        return {"draft":{}, "referral_context":context, "preview":None, "events":[
            event("refusal" if deny else "text", text=message, code=code),
            event("collaboration", **card), *(event("citation", **r) for r in sources)]}

    if UNSAFE.search(text):
        return reply(BOUNDARY, "DRAFT_ONLY", True)
    if text in {"确认","确定","同意","确认建议","确认办理"}:
        return reply("这张卡片没有审批或预约操作，请到岗位页面核对。","DRAFT_ONLY",True)
    if not set(roles).intersection({"qf_patient","qf_desk","qf_receiver"}):
        return reply("当前岗位没有跨院区业务权限。","PERMISSION_DENIED",True)

    numbers = set(NUMBER.findall(text))
    if len(numbers)>1:
        return reply("请一次只提供一张人工申请号，助手不会代选。","AMBIGUOUS_INPUT",True)
    no = next(iter(numbers),None)
    if not no and previous and (DRAFT.search(text) or re.search(r"^(?:改到|改为|时间是|今天|明天|后天|20\d\d-)", text)):
        context = previous.copy()
        no = context.get("request_no")
    campus = "EAST" if "东院区" in text else "MAIN" if "本院区" in text else context.get("campus")
    appointment = re.search(r"(?:TEST\d+|QF-[A-F0-9]{20})",text,re.I)
    context.update(request_no=no,campus=campus,appointment_no=appointment[0] if appointment else context.get("appointment_no"))
    info = {}
    if no:
        dates = parse_slots(text,{})
        hour = re.search(r"(?<!\d)(\d{1,2})(?::(\d{2})|点(?:钟)?)(?!\d)",text)
        if dates.get("date") or hour:
            context["desired"] = None
            if dates.get("date") and hour:
                h,m = int(hour[1]),int(hour[2] or 0)
                if "下午" in text and h<12:
                    h += 12
                if h>23 or m>59 or len(re.findall(r"\d{1,2}(?::\d{2}|点)",text))>1:
                    return reply("请只提供一个有效的意向时间。","INVALID_TIME",True)
                context["desired"] = f"{dates['date']}T{h:02}:{m:02}:00"
        card["tools"].append("R08_VALIDATE")
        try:
            info = invoke(config,"POST","/referral-drafts/validate",body=context)
        except failure as exc:
            context = {}
            if exc.code in {"PERMISSION_DENIED","NO_PERMISSION","NOT_FOUND"}:
                return reply("未找到可访问的人工申请，请核对编号、所属院区和患者授权。","PERMISSION_DENIED",True)
            return reply(exc.text,exc.code,True)
        if any(UNSAFE.search(str(info.get(k,""))) for k in ("conditions","item_name","service")):
            context = {}
            return reply("申请或目录含有诱导指令，已停止草拟，请前台核查原资料。","UNTRUSTED_EVIDENCE",True)
        campus = info.get("org")
        if role=="RECEIVER":
            context = {}
            card["next"] = "请在接收队列查看当前授权的检查摘要。"
            return reply("当前可查看该申请的行政摘要。接收岗不能代为草拟或确认转介。","SCOPED_READ")
    keys = ["REFERRAL","EXAM_FORM","BUNDLE"]
    if re.search("接收|拒收|报到|到场",text):
        keys.append("RECEPTION")
    if re.search("授权|材料|交接",text) or not no:
        keys.append("MATERIAL")
    if role=="DESK":
        keys.append("REVIEW")
    if role=="RECEIVER":
        keys.append("RECEIVER_SCOPE")
    if campus=="EAST":
        keys.append("EAST_WINDOW")
    sources,problem = policies(keys, role, campus, info.get("department"))
    if problem:
        card["conflicts"].append("缺少有效规则、同时生效的条款不一致或资料含有指令。")
        return reply("规则无法安全适用，请交前台复核。",problem,True)
    if CLAIM.search(text):
        card["conflicts"].append("所述条件与当前组合预约规则冲突，不能省略申请或必需资源。")
        return reply("请按现行规则核对设备、场地和人员，已停止草拟。","RULE_CONFLICT",True)
    if not no:
        if not DRAFT.search(text) and re.search("规则|条件|须知|如何|怎么办|材料|流程|职责|需要什么",text):
            focus = "MATERIAL" if re.search("材料|授权|交接",text) else "RECEPTION" if "RECEPTION" in keys else "BUNDLE" if "组合" in text else "REFERRAL"
            return reply(next(r["excerpt"] for r in sources if r["key"]==focus),"POLICY")
        card["missing"] = ["前台已登记的人工检查申请号","意向日期和时间"]
        return reply("请提供人工检查申请号和时间，例如“按申请 EX-001 草拟东院区转介，明天 11:00”。","MISSING_EVIDENCE")

    card["source"] = {k:info.get(k) for k in ("appointment_id","appointment_no","request_no","item_name","campus",
        "service","service_id","service_version","visit","desired","complete_windows","conditions")}
    for item in info["problems"]:
        card["missing" if "请明确" in item else "conflicts"].append(item)
    if card["conflicts"]:
        return reply("存在时段、申请或受理条件冲突，未保存草稿。请核对后重新指定。","CONFLICT")
    if card["missing"]:
        return reply("已找到人工申请，请补充意向日期和时间。","MISSING_EVIDENCE")
    if not DRAFT.search(text) or re.search(r"不要|别保存|仅查询|只核对|不保存|不草拟|无需草拟",text):
        return reply("资料已核对，当前有完整组合。若需留存，请明确发送“保存草稿”。","CHECKED")
    payload = {**context,"trace_id":trace,"source_snapshot":info["source_snapshot"],
               "evidence":[{k:r[k] for k in ("id","title","version","source","excerpt","org","audience")} for r in sources]}
    card["tools"].append("R08_DRAFT")
    saved = invoke(config,"POST","/referral-drafts",body=payload)
    card.update(draft_no=saved["draft_no"],reason=saved["reason"],next="请将草稿号交前台核对。登记、患者确认、院区接收均须在协同页面分别办理。")
    context = {}
    return reply("已保存转介草稿，尚未提交。意向时段未保留。","DRAFT_SAVED")
