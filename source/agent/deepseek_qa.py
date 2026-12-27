"""DeepSeek sentence ranking and explicitly authorized general Q&A."""
import json
import logging
import os
import re

import httpx

MODEL = "deepseek-flash"
URL = "https://api.deepseek.com/chat/completions"
LOG = logging.getLogger("qf.deepseek")

# These fixed labels are the only information about queries and documents in requests.
TOPICS = (
    ("地点", r"哪里|哪儿|哪个窗口|几楼|地点|服务台|前台|报到区|候诊区|登记台|窗口|楼层"),
    ("材料", r"材料|证件|纸质|资料|身份证|带什么|带啥|携带|凭证"),
    ("时限", r"提前|最晚|截止|时限|两小时|[0-9]+.{0,2}点整|边界"),
    ("时段", r"几点|开门|关门|接待时间|时段|节假日|周[一二三四五六日]|上午|下午"),
    ("费用", r"费用|收费|付费|多少钱|票据|发票|金额"),
    ("流程", r"流程|步骤|怎么|先|然后|再|就诊|看诊|初诊|复诊|报到|登记|叫号"),
    ("陪同", r"监护人|陪同|陪护|家长"),
    ("隐私", r"隐私|脱敏|个人信息|核验|保护"),
    ("取消", r"取消|退号|退掉|改约|返还"),
    ("预约", r"预约|挂号|再约|号源|名额|余号"),
    ("例外", r"若|如果|遇到|无法|不能|失败|暂时|不一致"),
)
TAG_PATTERNS = [(tag,re.compile(pattern)) for tag,pattern in TOPICS]
SYSTEM_PROMPT = (
    "你对门诊行政资料中的句子做相关性排序。每行只含句子编号与固定主题标签。"
    "按问题关注点选择最相关的一至三句，步骤按流程顺序。若有规则条件，优先保留含条件的句子。"
    '只返回 JSON {"sentence_ids":[1,2]}，无法选择时返回 {"sentence_ids":[]}。'
)
GENERAL_PROMPT = (
    "你是通用信息和写作助手。直接回答当前问题，适合时给一个实际例子。按用户指定的语言回答，否则沿用提问语言。"
    "你无法访问实时数据或门诊的内部记录。遇到本门诊的具体事实或实时情况，请说明需要本地记录，"
    "不要编造位置、费用、人数、等待时间、政策、预约结果或任何机构信息。"
    "不提供诊断、用药、报告解读或个体医疗建议，不收集个人资料，不办理预约或取消预约。"
    "用纯文本简洁回答，最多六段。"
)
SENSITIVE = re.compile(
    r"\[已隐去\]|QF-[A-F0-9]{20}|(?:\d[\s\-·]*){7,}"
    r"|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|https?://|(?:sk-)[A-Z0-9_-]{8,}"
    r"|身份证|证件号|银行卡|社保卡号|病历|体检单|检验报告|化验|影像报告|检查结果|化验单"
    r"|我的(?:姓名|名字|电话|手机|地址|密码|账号|账户|预约|挂号|症状|病情)"
    r"|我叫|姓名\s*[:：]|住址|联系电话|个人信息|密码\s*[:：]|API\s*Key\s*[:：=]"
    r"|发烧|发热|咳嗽|腹痛|胸痛|头晕|出血|血压|血糖|药物剂量|处方"
    r"|\b(?:medical record|test results?|symptoms?|prescriptions?|blood pressure|blood sugar)\b",
    re.IGNORECASE,
)


def configured():
    return bool(os.getenv("DEEPSEEK_API_KEY", "").strip())


def tags(value):
    return [tag for tag,pattern in TAG_PATTERNS if pattern.search(value)]


def general_answer(question, *, consent):
    """Send a single screened message after the sender opted in for this turn."""
    if consent is not True:
        return "disabled", ""
    if SENSITIVE.search(question):
        return "sensitive", ""
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return "unconfigured", ""
    request = {
        "model": MODEL,
        "messages": [{"role":"system", "content":GENERAL_PROMPT}, {"role":"user", "content":question}],
        "thinking": {"type":"enabled"},
        "reasoning_effort": "low",
        "max_tokens": 768,
        "stream": False,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(15.0,connect=3.0),follow_redirects=False) as client:
            response = client.post(URL,headers={"Authorization":"Bearer " + key},json=request)
        response.raise_for_status()
        choice = response.json()["choices"][0]
        content = choice["message"]["content"]
        if choice["finish_reason"] == "stop" and isinstance(content,str) and content.strip():
            return "answer", content.strip()[:1600]
    except httpx.HTTPStatusError as exc:
        LOG.warning("DeepSeek general fallback: HTTP %s",exc.response.status_code)
    except (httpx.RequestError,ValueError,TypeError,KeyError,IndexError) as exc:
        LOG.warning("DeepSeek general fallback: %s",type(exc).__name__)
    return "unavailable", ""


def choose_sentences(question_tags, sentence_tags):
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key or not question_tags:
        return []
    # Intersect with constants again at the boundary, so runtime strings can never reach the request.
    focus = [tag for tag,_ in TAG_PATTERNS if tag in question_tags]
    rows = [{"n":index,"tags":[tag for tag,_ in TAG_PATTERNS if tag in labels]}
            for index,labels in enumerate(sentence_tags[:16],1)]
    if not focus or not any(set(row["tags"]).intersection(focus) for row in rows):
        return []
    request = {
        "model": MODEL,
        "messages": [{"role":"system","content":SYSTEM_PROMPT},
                     {"role":"user","content":json.dumps(
                         {"focus":focus,"sentences":rows},ensure_ascii=False)}],
        "thinking": {"type":"disabled"},
        "response_format": {"type":"json_object"},
        "max_tokens": 96,
        "stream": False,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(7.0,connect=3.0)) as client:
            result = client.post(URL,headers={"Authorization":"Bearer " + key},json=request)
        result.raise_for_status()
        completion = result.json()["choices"][0]
        if completion["finish_reason"] != "stop":
            return []
        numbers = json.loads(completion["message"]["content"])["sentence_ids"]
        if (not isinstance(numbers,list) or not 1 <= len(numbers) <= 3 or
                not all(type(n) is int and 1 <= n <= len(rows) for n in numbers)):
            return []
        selected = list(dict.fromkeys(numbers))
        if any(set(rows[n-1]["tags"]).intersection(focus) for n in selected):
            return selected
    except httpx.HTTPStatusError as exc:
        LOG.warning("DeepSeek request fallback: HTTP %s",exc.response.status_code)
    except (httpx.RequestError,ValueError,TypeError,KeyError,IndexError) as exc:
        LOG.warning("DeepSeek request fallback: %s",type(exc).__name__)
    return []
