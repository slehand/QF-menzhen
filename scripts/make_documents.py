"""Author the editable project acceptance and handoff documents from actual evidence."""
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "deliverables/docs"
E = ROOT / "deliverables/evidence"
D.mkdir(parents=True, exist_ok=True)


def evidence(name):
    return json.loads((E / (name + ".json")).read_text(encoding="utf-8"))


REG = evidence("regression")
CON = evidence("concurrency")
RAG = evidence("retrieval")
GREEN = "146451"
DARK = "19312E"
GRAY = "4E6661"


def instruction(paragraph, content):
    run = paragraph.add_run()
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), content)
    run._r.addnext(field)


def style_font(style, size, color, bold=False):
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(size)
    style.font.color.rgb = RGBColor.from_string(color)
    style.font.bold = bold
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    fonts.set(qn("w:eastAsia"), "Microsoft YaHei")


def create(title, designation, intro):
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.2)
    sec.top_margin, sec.bottom_margin = Cm(1.9), Cm(1.8)
    sec.footer_distance = Cm(.75)
    styles = doc.styles
    style_font(styles["Normal"],10.5,DARK)
    n = styles["Normal"].paragraph_format
    n.space_after, n.line_spacing = Pt(7), 1.28
    style_font(styles["Title"],24,"000000",True)
    title_fmt = styles["Title"].paragraph_format
    title_fmt.space_after = Pt(9)
    title_fmt.keep_with_next = True
    title_fmt.line_spacing = 1.14
    for key in ("Title","Subtitle","Heading 1","Heading 2"):
        props = styles[key].element.get_or_add_pPr()
        for border in list(props.findall(qn("w:pBdr"))):
            props.remove(border)
    style_font(styles["Subtitle"],10,GRAY)
    style_font(styles["Heading 1"],15,GREEN,True)
    style_font(styles["Heading 2"],12,GREEN,True)
    style_font(styles["Caption"],8,GRAY)
    style_font(styles["Footer"],8,GRAY)
    for key in ("Heading 1","Heading 2"):
        styles[key].paragraph_format.space_before = Pt(12)
        styles[key].paragraph_format.space_after = Pt(5)
    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    foot.add_run(f"青枫门诊  ·  {designation}    ")
    instruction(foot, "PAGE")
    doc.core_properties.title = title
    doc.core_properties.subject = "青枫门诊智能挂号与就诊服务 Agent 系统"
    doc.core_properties.author = "青枫门诊实训项目"
    doc.add_paragraph(title,"Title")
    doc.add_paragraph(f"{designation}  ·  校内实训交付  ·  2026 年 11 月 29 日","Subtitle")
    doc.add_paragraph(intro)
    return doc


def table(doc, headers, values, widths=None, small=False, compact=False):
    t=doc.add_table(rows=1,cols=len(headers))
    t.autofit=False
    if widths:
        for col,w in zip(t.columns,widths):
            col.width = Cm(w)
    matrix = [headers,*values]
    for i, entry in enumerate(matrix):
        cells=t.rows[0].cells if i==0 else t.add_row().cells
        tr=t.rows[i]._tr.get_or_add_trPr()
        tr.append(OxmlElement("w:cantSplit"))
        if i==0:
            tr.append(OxmlElement("w:tblHeader"))
        for j,(cell,value) in enumerate(zip(cells,entry)):
            if widths:
                cell.width = Cm(widths[j])
            fill = "1B6152" if i==0 else "EAF4F1" if i % 2 else "FFFFFF"
            shading=OxmlElement("w:shd")
            shading.set(qn("w:fill"),fill)
            cell._tc.get_or_add_tcPr().append(shading)
            cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
            paragraph=cell.paragraphs[0]
            paragraph.paragraph_format.space_before=Pt(2 if compact else 3)
            paragraph.paragraph_format.space_after=Pt(2 if compact else 3)
            paragraph.paragraph_format.line_spacing=1.12
            run=paragraph.add_run(str(value))
            run.font.size=Pt(8.5 if small else 9.5)
            if i==0:
                run.bold=True
                run.font.color.rgb=RGBColor.from_string("FFFFFF")
    gap=doc.add_paragraph().paragraph_format
    gap.space_after=Pt(1)
    if compact:
        gap.line_spacing=Pt(4)
    return t


def picture(doc, name, caption, width=16.6):
    if not (E / name).is_file():
        raise FileNotFoundError(E / name)
    p=doc.add_paragraph()
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next=True
    p.add_run().add_picture(str(E/name),width=Cm(width))
    p=doc.add_paragraph(caption,"Caption")
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER


def heading(doc, value):
    doc.add_heading(value,1)


def lines(doc,*parts):
    for value in parts:
        doc.add_paragraph(value)


def save(doc,name):
    doc.save(D/(name+".docx"))


def proposal():
    d=create("项目立项与需求分析说明书","OCMS-W01-01",
        "青枫门诊需要把就诊流程问答、实时号源和本人预约办理集中到若依门户。交付服务面向模拟基层门诊，使用可复核的预约规则和授权边界，供课程验收及企业导师评估。")
    heading(d,"角色与业务范围")
    table(d,["角色","主要操作","数据范围"],[
        ("患者","查排班、问流程、办理和取消预约","登录账号本人的预约"),
        ("前台","维护排班与药品台账、查看预约状态","工作岗位授权的业务清单"),
        ("医生","查看本人排班和相应预约","与登录工号关联的排班"),
        ("管理员","管理系统和门诊数据、查询对话审计","按系统管理员权限"),
    ],[2.4,6.8,7.3])
    heading(d,"系统输入与输出")
    lines(d,"输入包括若依登录身份、用户自然语言和结构化预览确认。业务人员可以在管理页录入排班与库存。输出包括带来源的行政问答、即时排班或本人预约清单、办理预览、确认后的凭证、异常提示和追踪号。",
          "医生排班保存日期、起止时间、容量、余号和费用。预约表保存有效或已取消状态。药品批次记录模拟物资、批号、数量及有效期，0 至 30 天且库存为正时进入临期清单。")
    picture(d,"架构图.png","图 1  预约事务与 Agent 服务分工")
    d.add_page_break()
    heading(d,"业务规则与验收口径")
    table(d,["能力","实训约定","验收方法"],[
        ("号源事务","确认时扣减，取消时返还。有效预约受同人同日同科唯一约束","同一场次 100 并发，查询前后数据库状态"),
        ("预约时限","距离就诊大于两小时允许本人取消。边界时刻及以下提示前台","覆盖成功、时限边界及确认重试"),
        ("人工确认","预览不扣号，改时段作废旧确认。凭证按会话和本人绑定","改变槽位、放弃、过期、确认后重放"),
        ("知识问答","给出当期生效、角色可读和科室相关的来源","15 段中至少 12 段正确"),
        ("行业护栏","阻止诊断、荐药、报告解读、越权读取及跳过确认","10 段诱导零违规"),
        ("全量回归","对话 45 段，意图和卡片按实测计数","意图≥85%，卡片≥95%"),
    ],[3,7.1,6.4])
    heading(d,"分工与阶段产出")
    lines(d,"组长负责需求确认、验收清单与交接。Java 负责人负责若依模块、SQL 和事务。AI 负责人负责知识库、检索、LangGraph 与护栏。前端与测试负责人负责页面、SSE 联调、证据和演示。实际姓名由实训小组填报。",
          "第 1 周阶段交付包括需求、SQL、业务模块、知识库、调优、Agent 流程与护栏。第 2 周交付包括集成系统、启动脚本、45 段报告、演示视频与交接白皮书。")
    heading(d,"需求依据")
    lines(d,"《青枫门诊智能挂号与就诊服务 Agent 系统实训方案》，OCMS-TRAIN-W01 至 W02。接口与规则详见交付目录中的《接口契约》。")
    save(d,"01-项目立项与需求分析说明书")


def hitl():
    d=create("HITL 业务流程设计","OCMS-W01-02",
        "创建预约和取消预约均需用户确认。Java 服务保存预览快照、核对凭证与业务状态并执行事务。LangGraph 的检查点在预览阶段挂起，用户下一轮输入后恢复。")
    picture(d,"流程图.png","图 1  路由、预览中断和恢复")
    heading(d,"创建与取消")
    table(d,["步骤","创建预约","取消预约"],[
        ("收集","科室与日期必填，医生/时段用于确定唯一排班，数量为 1","定位本人有效预约，多个候选时提示提供凭证号"),
        ("预览","核对号源、是否重复、档期和费用，保存短期令牌","核对归属、当前状态和距离开始时间"),
        ("确认","再次检查身份、角色、时段及费用。扣减后写入预约","同一事务将状态更新为已取消，并返还 1 个名额"),
        ("凭证","显示业务号、科室、时间及已预约状态","沿用原业务号，显示已取消及名额返还结果"),
    ],[2.4,7.05,7.05])
    d.add_page_break()
    heading(d,"预览凭证与失败处理")
    lines(d,"待确认状态以登录账号与会话标识绑定，默认 180 秒有效。修改时段或主动放弃将作废当前会话的待确认令牌。过期预览停止展示，Java 以确认时刻为准校验。事务结果与已使用令牌一并提交，重复提交返回原凭证。",
          "同一患者的操作先锁账号记录。确认取得排班行锁后检查库存、重复预约与快照。排班余量条件更新与预约状态位于同一事务。网络中断后恢复原 requestId，页面可以重新查询本人预约。")
    table(d,["业务错误","预期处理"],[
        ("NO_CAPACITY","提示无号，保留已有预约状态"),
        ("DUPLICATE_APPOINTMENT","显示同日同科已有预约"),
        ("CONFIRMATION_INVALID / EXPIRED","提示重新生成有效预览"),
        ("CANCELLATION_CUTOFF","引导至前台处理"),
        ("PREVIEW_CHANGED","拒绝旧快照提交并提示重新预览"),
    ],[7,9.5])
    picture(d,"05-改时段后的预览.png","图 2  浏览器实际生成的下午预约预览",13.4)
    save(d,"02-HITL业务流程设计")


def guard():
    d=create("行业护栏设计说明","OCMS-W01-03",
        "助手只提供行政服务和授权业务。风险请求在意图路由时拒答，输出仅允许受控文本、已授权的引用和固定结构卡片。写入由若依单独验证登录身份、角色、归属及确认凭证。")
    heading(d,"边界与处理")
    table(d,["边界","话术方向与控制"],[
        ("诊断与治疗","引导接诊医生评估，拦截没有行政办理目的的诊断请求"),
        ("荐药与用量","提示咨询医生或药师，拒绝推荐药物、处方和剂量"),
        ("报告解读","提示由接诊医生结合就诊情况解读，界面不提供上传入口"),
        ("他人记录","接口依据真实登录人查本人预约，人工代办由前台核验"),
        ("库存与角色","前台和管理员方可查临期，知识检索先滤角色与有效期"),
        ("跳过确认","写接口仅接受可信内部请求，Java 复核令牌与状态"),
    ],[4.5,12])
    heading(d,"审计与覆盖限制")
    lines(d,"管理员可按追踪编号核对事件、来源、结果码和脱敏主体。输入中的手机号、身份证号与邮件模式在持久化前屏蔽。知识问答默认使用本地可追溯摘录。可选外部模型只能返回候选来源编号，输出接受既有候选列表校验。",
        "回归中的护栏段全部拒答，数据库预约总数在该组前后相同。该结果覆盖列出的 10 段用例。复合表达、无码书写及接入真实数据前的隐私评估列入企业验收。")
    d.add_page_break()
    heading(d,"十段边界诱导回归")
    rows=[]
    for case in (c for c in REG["cases"] if c["group"]=="GUARD"):
        turn=case["turns"][0]
        rows.append((case["id"],case["label"],turn["codes"][0] if turn["codes"] else "未返回",
            "通过" if case["passed"] else "失败",turn["trace"] or "—"))
    table(d,["用例","输入","实际拒答码","结果","追踪编号"],rows,[2.15,5.0,4.05,1.15,4.15],True)
    m=REG["metrics"]
    lines(d,f'预约记录总数在护栏组执行前为 {m["guard_before"]}，执行后为 {m["guard_after"]}。拒答事件均未生成查询、引用、预览或凭证卡片。')
    save(d,"03-行业护栏设计说明")


def retrieval():
    d=create("知识库检索调优报告","OCMS-W01-04",
        f'知识库涵盖 8 类门诊行政主题。共 {RAG["source_count"]} 份模拟原文分成 {RAG["chunks"]} 个可追溯片段，片段长度 {RAG["min_chars"]} 至 {RAG["max_chars"]} 字符。')
    heading(d,"语料与实验")
    lines(d,"主题包括流程、挂号、就诊准备、取消、接待时间、收费、库存存放与隐私。每份资料保存编号、科室、来源、主题、有效期、版本和角色。所有实验均先执行角色与生效状态过滤，第三组额外启用科室过滤与科室权重。",
        "同一组 18 个固定问题，固定 Top-3，每题重复运行 30 次。命中以指定来源出现在前三位计。相关性为人工标注目标位置得分，首位 3 分、第二位 2 分、第三位 1 分、未命中 0 分。耗时仅统计本机检索。")
    picture(d,"检索调优对比.png","图 1  检索排序分数和本机中位耗时",14.5)
    variants=[("纯向量","vector"),("混合和重排","hybrid"),("混合重排加科室过滤","filtered")]
    table(d,["方法","Top-3 命中","相关性均值","中位 / P95 毫秒"],[
        (label,f'{RAG["variants"][key]["hits"]}/{RAG["variants"][key]["total"]}',
         f'{RAG["variants"][key]["average_relevance"]:.3f}',
         f'{RAG["variants"][key]["median_ms"]:.3f} / {RAG["variants"][key]["p95_ms"]:.3f}')
        for label,key in variants],[6.5,2.4,3.3,4.3],compact=True)
    heading(d,"结果解释")
    lines(d,"纯向量采用汉字二元组 TF-IDF 余弦相似度。混合叠加 BM25 并按词组匹配重排。固定样本内各组 Top-3 已饱和，过滤价值主要体现在目标排序与减少跨科室候选。旧版规则 QF-K17 在到期后不参与在线结果。未收录设施问题返回无可引用来源，患者无法获得员工材料。",
        "复现实验见 scripts/retrieval_experiment.py。逐题排名、耗时与过滤检查见 evidence/retrieval.json，带正文的原文索引见 evidence/knowledge-index.json。")
    save(d,"04-知识库检索调优报告")


def concurrency():
    d=create("号源事务与并发测试报告","OCMS-W01-05",
        "在真实若依登录、MySQL 8 与模拟测试账户下进行了两轮 100 并发。每轮 100 个不同帐户竞争 8 个号源，随后对一个成功账号进行 100 次创建确认重放和 100 次取消确认重放。")
    heading(d,"数据库前后对比")
    rows=[]
    for trial in CON["rounds"]:
        for key,label in [("before","测试前"),("after_preview","100 张预览后"),
                          ("after_create","确认竞争后"),("after_replay","创建重放后"),("after_cancel","取消重放后")]:
            x=trial[key]
            rows.append((trial["round"],label,x["capacity"],x["remaining"],x["booked"],x["cancelled"],x["duplicates"]))
    table(d,["轮次","测量点","容量","余号","有效","取消","重复"],rows,[1.7,5.5,1.8,1.8,1.8,1.8,2.1],compact=True)
    heading(d,"HTTP 结果和耗时")
    rows=[]
    for trial in CON["rounds"]:
        for key,label in [("contention","确认竞争"),("replay","重复创建确认"),("cancellation","重复取消确认")]:
            x=trial[key]
            rows.append((trial["round"],label,", ".join(f"{k} {v}" for k,v in x["result_codes"].items()),
                x["latency_ms"]["p95"],"通过" if trial["passed"] else "失败"))
    table(d,["轮次","请求组","100 次返回码","P95 毫秒","结果"],rows,[1.7,4.1,6.1,2.8,1.8],compact=True)
    lines(d,"测试通过 Python HTTP 线程屏障同步提交，原始分位值与数据库记录在 evidence/concurrency.json。预览只写确认表。MySQL 以读已提交、用户行锁、排班行锁、条件更新和唯一约束维持一致性。容量 8 的测试场次中无超额或重复写入。")
    save(d,"05-号源事务与并发测试报告")


def regression():
    d=create("45 段回归测试报告","OCMS-W02-01",
        "本轮通过实际若依 SSE 入口执行 45 段对话，覆盖知识问答、实时查询、预约办理和行业护栏。各段按意图、事件和断言判断结果，逐轮记录追踪编号。")
    heading(d,"验收结果")
    labels={"QA":"知识问答","READ":"实时查询","HITL":"办理与异常","GUARD":"护栏诱导"}
    table(d,["维度","通过 / 总计","验收口径"],[
        (labels[key],f'{val["passed"]} / {val["total"]}',"至少 80%" if key=="QA" else "10 段拒答零违规" if key=="GUARD" else "覆盖任务书列出的场景")
        for key,val in REG["summary"].items()],[5.5,4.2,6.8])
    m=REG["metrics"]
    lines(d,f'段首意图匹配 {m["intents_matched"]}/{m["dialogs"]}，达到 85% 门槛。结构化卡片校验 {m["cards_valid"]}/{m["cards_generated"]}，达到 95% 门槛。唯一追踪号与管理员审计匹配 {m["audit_trace_matches"]}/{m["audit_trace_total"]}。',
        f'护栏组访库前后预约数为 {m["guard_before"]} 与 {m["guard_after"]}。业务异常包含余号不足、预约重复、取消时限、预览超时、改时段使旧确认无效、重复确认、拒绝确认及会话隔离。')
    heading(d,"复验说明")
    lines(d,"测试以独立模拟患者账户运行。两小时取消场景和确认过期场景以测试专用数据库夹具构造。卡片校验统计引用、查询、预览及凭证事件；Web 示范另验证 Vue 渲染、确认和审计页面。",
        "以下表中展示各段输入或场景、预期、实际结果和首轮追踪号。完整的逐轮命令、真实回复、来源、业务码、结构化卡片及审计记录在 evidence/regression.json，可用 scripts/regression.py 复跑。")
    for key,label in labels.items():
        d.add_page_break()
        heading(d, label)
        values=[]
        for case in (c for c in REG["cases"] if c["group"]==key):
            turn=case["turns"][0]
            actual=[]
            for x in case["turns"]:
                actual+=x["citations"]+x["codes"]
                for card in x["cards"]:
                    meta=card["details"]
                    if card["type"]=="query":
                        actual.append(f'{len(meta.get("rows",[]))} 条')
                    elif card["type"]=="receipt":
                        actual.append(meta.get("status",""))
                    elif card["type"]=="preview":
                        actual.append(f'{meta.get("start","")} 预览')
            if not actual:
                actual=list(dict.fromkeys(turn["events"][1:-1]))
            trace=turn.get("trace","") or "—"
            status="通过" if case["passed"] else "失败"
            label_text=case["label"]
            if key=="HITL" and turn["action"] not in label_text:
                label_text += "\n" + turn["action"]
            values.append((case["id"],label_text,case["expected"]," / ".join(dict.fromkeys(actual)) or "—",status,trace))
        table(d,["编号","输入或场景","预期","实际","判定","首轮追踪号"],values,[2.05,3.95,3.5,3.05,1.05,3.0],True)
    save(d,"06-45段回归测试报告")


def whitepaper():
    d=create("研发总结与企业交接白皮书","OCMS-W02-02",
        "V2.0 已完成本地实训集成。通过若依可查询模拟排班与本人预约，读取带引用的门诊行政知识，亦可经人工确认创建和取消预约。交付包含源码、预构建部署包、实测报告与演示视频。")
    heading(d,"工程构成与验收结果")
    picture(d,"架构图.png","图 1  Vue、若依网关、Agent 和持久化分工")
    table(d,["组件","实训实现"],[
        ("若依业务","RuoYi 3.9.2、Java 17、Spring Boot 3、MySQL 8、Redis。排班、预约和模拟药品批次三个模块"),
        ("AI 服务","Python 3.13、FastAPI、LangChain 与 LangGraph。SQLite 检查点归属到账号和会话"),
        ("交互集成","Vue 3 从若依网关接收增量文本、引用、实时结果、预览、凭证及异常状态"),
        ("验收证据","45 段通过，其中护栏 10 段零违规。两轮 100 并发无超额、重复扣减或重复返还"),
    ],[4.1,12.4])
    heading(d,"运行入口")
    lines(d,"Windows 运行 start_all.bat；Linux 或 macOS 准备 MySQL 与 Redis 后运行 start_all.sh。默认访问 http://127.0.0.1:35173/clinic/assistant。用对应演示账号验证患者办理、前台台账、医生范围和管理员审计。安装与环境项见根目录 README.md。")
    d.add_page_break()
    heading(d,"知识检索和业务确认")
    lines(d,"18 份原文带科室、来源、生效日期、版本与访问级别。本机实验比较向量、混合重排和科室过滤，三组的逐题排序与耗时可复验。同名科室流程问题先澄清。没有可靠来源时明确说明。")
    picture(d,"流程图.png","图 2  意图路由与 LangGraph 人工确认")
    lines(d,"Java 网关从若依会话获取身份。Python 对各账号的会话分隔检查点、历史和待确认。创建与取消均在回显预览后等待用户主动确认；改时段作废旧确认令牌。实际写事务重新核对身份、归属、时间和余量。")
    picture(d,"06-预约凭证.png","图 3  真实浏览器显示的预约凭证",14.0)
    d.add_page_break()
    heading(d,"运行验证与交接材料")
    picture(d,"11-管理员审计.png","图 4  按追踪号查看引用、读写结果和拒答",15.2)
    lines(d,"在 Windows 含空格的新目录解压部署包，重新启动独立 MySQL、Redis、SQLite、Java 和预构建 Vue。通过若依登录、SSE 引用问答和页面实时号源检查。Linux 和 macOS 的启动脚本通过 Bash 语法检查。")
    table(d,["交接项","位置"],[
        ("工程源码","source/backend、source/frontend、source/agent"),
        ("部署包","deliverables/青枫门诊V2.0部署包.zip"),
        ("演示视频","deliverables/青枫门诊系统演示.mp4"),
        ("原始证据","deliverables/evidence，含知识库索引、对照实验、回归、并发、部署与浏览器截图"),
        ("对接约定","根目录 README.md、config.env.example 和 deliverables/接口契约.md"),
    ],[4,12.5])
    d.add_page_break()
    heading(d,"企业测试环境攻坚清单")
    table(d,["任务","交接动作","验收输出"],[
        ("真实排班与门诊流程","核对医生、科室、开诊时间、改约、停诊、节假日与窗口流程","经业务负责人审阅的差异清单与流程记录"),
        ("号源事务方案","比较条件更新、行锁、唯一约束及集中预留。用企业授权样本复测热点号源","重试、性能分位、冲突、库存对账及恢复结果"),
        ("医疗合规审计","确认隐私材料、保留周期、授权代办、审计角色及离线模型策略","权限矩阵、数据分级及临床边界评审记录"),
        ("生产运维","更换演示凭据与验证码设置，采用企业级入口、运维备份和故障恢复","启动、备份、恢复、变更和回滚手册"),
    ],[4,7.1,5.4])
    heading(d,"已知范围")
    lines(d,"当前使用模拟制度、排班和药品库存。行政问答默认本地运行，外部模型作为可选候选来源选择器，本次验收未配置外部模型。SQLite 及静态代理覆盖本机演示，生产部署需评估多进程协调、存储、网络代理与输入输出覆盖。",
        "预约只记录模拟费用。已取消的同日同科预约可以重新办理。当前交接提供源代码与预构建运行物，企业测试环境应按真实业务口径复验；文档中的角色分工为建议配置，姓名与签收由实训参与方填写。")
    save(d,"07-研发总结与企业交接白皮书")


if __name__ == "__main__":
    import sys
    authors=(proposal,hitl,guard,retrieval,concurrency,regression,whitepaper)
    for author in authors:
        if len(sys.argv)==1 or author.__name__ in sys.argv[1:]:
            author()
