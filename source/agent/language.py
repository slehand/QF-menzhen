"""Local language signals shared by knowledge search and workflow routing."""
import re
import unicodedata

DEPARTMENTS = ("全科", "儿科", "口腔科")
DEPARTMENT_NAMES = {
    "家庭医学科": "全科", "全科医学科": "全科", "家庭医生": "全科",
    "小儿科": "儿科", "儿童门诊": "儿科", "儿童科": "儿科", "小儿门诊": "儿科",
    "牙科": "口腔科", "牙医": "口腔科", "口腔门诊": "口腔科",
}
RELATIVE_TIMES = {
    "明儿": "明天", "今儿": "今天", "明早": "明天上午", "明午": "明天下午",
    "今早": "今天上午", "今下午": "今天下午", "后天早上": "后天上午", "晌午": "中午",
}
CANCEL = r"(?:取消|退号|退掉|撤销|退预约|退(?=吗|嘛|不|了|$))"
CANCEL_POLICY_QUESTION = re.compile(
    rf"(?:最晚|最迟|截止|规则|提前(?:多久|多长时间|几(?:个)?小时)|(?:还剩|只剩|不到).{{0,5}}小时).{{0,12}}{CANCEL}"
    rf"|{CANCEL}.{{0,8}}(?:规则|时限|截止|最晚|最迟|提前多久|提前几)"
    rf"|(?:还能|可不可以|能不能|能否).{{0,4}}{CANCEL}"
)
BOOK_REQUEST = re.compile(r"(?:帮我|给我|替我|我想(?!问|知道|了解)|我要|想要|我打算|我准备).{0,14}(?:挂.{0,5}号|预约|约个|约一|约.{0,5}(?:科|医生))")
CANCEL_REQUEST = re.compile(r"(?:帮我|给我|替我|我想|我要).{0,12}(?:退.{0,8}(?:号|预约)|撤.{0,6}(?:预约|挂号)|取消)")
OWN_RECORD = re.compile(r"(?:我|本人|自己).{0,10}(?:约了|挂了|订了|挂号单|预约单)|(?:查|看).{0,10}(?:我|本人|自己).{0,8}(?:预约|挂号)")
GENERAL_TASK = re.compile(r"(?:^|[，。,.])(?:请(?:你)?\s*)?(?:(?:帮|给|替)我\s*)?(?:写一|写封|写个|起草|润色|改写|翻译|总结|编写|举个例子)")
CROWDING = re.compile(r"人多不多|人.{0,3}多吗|会不会.{0,3}挤|拥挤|客流|排队.{0,5}(?:多久|长|多)|要等多久|候诊.{0,4}多久|忙不忙")
CROWD_PREFIX = re.compile(r"^(?:(?:请问|想问|我想问|那|去)\s*)*(?:今|明|后天|大后天|本周|这周|下周|周|一般|平时|通常|人多|排队|候诊|会不会|要等|忙不忙)")
CROWD_DATE_REPLY = re.compile(r"(?:那|就)?\s*(?:今天|明天|后天|大后天|(?:本|这|下)?周[一二三四五六日天]|20\d\d[-/年]\d{1,2}[-/月]\d{1,2}(?:日|号)?)\s*(?:上午|下午)?\s*(?:呢|吧)?[?？]?$")
AVAILABILITY = re.compile(
    r"还能约|能约到|能挂上|挂得到|有没有.{0,6}号|(?:还有|剩).{0,4}名额"
    r"|(?:哪|什么|有).{0,4}医生.{0,6}(?:坐诊|出诊|在班)|谁.{0,4}(?:坐诊|出诊)"
    r"|医生.{0,8}(?:何时|啥时候|什么时间|什么时候|几点).{0,6}(?:在班|坐诊|出诊)"
)
TIME_WORDS = r"几点|哪天|哪日|什么时候|何时|多早|多晚|时间|周[一二三四五六日天末]|双休日|工作日|礼拜|星期|节假日"
CHECK_IN = r"报到|登记|刷证|取号|领号|签到"
FOCUS = (
    ("rebook", rf"{CANCEL}.{{0,10}}(?:再约|重新|改挂)|重新挂号|号源何时返还|退.{0,4}了.{0,5}再挂"),
    ("cancel_rule", CANCEL_POLICY_QUESTION.pattern + r"|旧版取消|改约规则|不到两小时.{0,8}(?:退|取消)"),
    ("privacy", r"隐私|脱敏|个人信息|信息核验|信息保护|查询权限|(?:证件号码|身份证号|手机号码?).{0,8}(?:发|填|交|输)"),
    ("invoice", r"发票|票据|开票|报销单"),
    ("fee", r"挂号费|收费|多少钱|费用|怎么收钱|收多少|额外付"),
    ("stock_rule", r"临期.{0,7}(?:规则|标准|怎么算|范围|多少|几天)|(?:距|离|还有).{0,9}到期.{0,8}(?:算|判)|过期规则"),
    ("stock_storage", r"药品?.{0,5}(?:储存|存放|怎么放)|(?:药品)?库房.{0,6}(?:规则|存放|怎么记|台账)|储存条件|存放台账"),
    ("limit", r"(?:同科|同一天|一天).{0,10}(?:次|几笔|两笔|多笔|几单|限|两个)|一人.{0,8}(?:两|几个).{0,3}号|挂号次数|限约|重复挂号|预约限制"),
    ("materials", r"携带|带.{0,6}(?:什么|啥|哪些|证件|身份证|材料|资料|东西)|拿.{0,6}(?:什么|啥|哪些|证件|材料|资料|东西)|就诊准备|到院.{0,5}准备|需要准备|要准备.{0,5}(?:什么|啥|哪些|证件|材料|资料|东西)|监护证件"),
    ("waiting", r"候诊|等叫号|等候区|等号|排队等|在哪里等"),
    ("companion", r"陪同|陪护|谁带娃|要.{0,4}家长|(?:监护人|家长|大人|父母).{0,8}(?:一定|必须|要去|去吗|一起|跟着)"),
    ("hours", rf"(?:{TIME_WORDS}).{{0,10}}(?:开门|关门|接待|报到|上班|下班|有人|营业|看诊|开放)|(?:{CHECK_IN}).{{0,6}}(?:几点|时间|什么时候)|营业时间|服务时间|开放时间"),
    ("followup", r"复诊|第二次来|上次来过|回来复查"),
    ("arrival", rf"{CHECK_IN}|(?:到了|到院|进门).{{0,7}}(?:先|去哪里|往哪|去哪|怎么)|(?:几楼|哪个窗口|往哪走|怎么走)"),
    ("arrival", r"首次|第一次|头一回|头一次|没来过|初次|初诊|怎么就诊|就诊流程"),
    ("book_guide", r"(?:挂号|预约).{0,6}(?:流程|怎么挂|怎么办|怎么约|规则)|(?:怎么|如何).{0,5}(?:挂号|预约)"),
)
QUESTION_FOCUS = [(name, re.compile(pattern)) for name, pattern in FOCUS]


def normalize(text):
    value = unicodedata.normalize("NFKC", text)
    for source, target in {**DEPARTMENT_NAMES, **RELATIVE_TIMES}.items():
        value = value.replace(source, target)
    value = re.sub(r"(?:星期|礼拜)([一二三四五六日天])", r"周\1", value)
    return value.replace("报个到", "报到").replace("报道", "报到").replace("早上", "上午")


def departments(text):
    return tuple(dept for dept in DEPARTMENTS if dept in text)


def clinic_crowding(text):
    return CROWDING.search(text) and (departments(text) or CROWD_PREFIX.search(text) or
                                     re.search(r"青枫|你们|这里|门诊", text))


def knowledge_focus(text):
    explicit = next((name for name, pattern in QUESTION_FOCUS if pattern.search(text)), None)
    if explicit:
        return explicit
    if departments(text) and re.search(r"在哪|去哪|何处|什么地方", text):
        if not (AVAILABILITY.search(text) or BOOK_REQUEST.search(text) or OWN_RECORD.search(text)):
            return "arrival"
    return None


def department_reply(text):
    return re.fullmatch(rf"(?:那|就是|是|想问|我问|我说的是)?\s*(?:{'|'.join(DEPARTMENTS)})(?:的?呢|啊|吧|的)?[?？。！!]?", text)
