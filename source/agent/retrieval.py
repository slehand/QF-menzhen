"""Rebuildable local retrieval with citations and metadata filters."""
import argparse
import json
import math
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.runnables import RunnableLambda

import deepseek_qa
from language import departments, knowledge_focus, normalize

BASE = Path(__file__).resolve().parent
MODES = ("vector", "hybrid", "filtered")
TOP_K = max(1, min(5, int(os.getenv("QF_TOP_K", "3"))))
FOCUS_TOPIC = {
    "arrival": "流程", "followup": "流程", "waiting": "流程", "companion": "流程",
    "materials": "准备", "hours": "服务时间", "fee": "收费", "invoice": "收费",
    "cancel_rule": "取消", "rebook": "取消", "book_guide": "挂号", "limit": "挂号",
    "privacy": "隐私", "stock_rule": "药品储存", "stock_storage": "药品储存",
}
TITLE_HINTS = {
    "arrival": r"首次|初诊", "followup": r"复诊|候诊", "waiting": r"候诊", "companion": r"陪护",
    "cancel_rule": r"时间规则", "rebook": r"重新预约", "stock_rule": r"临期", "stock_storage": r"存放",
}
FLOOR = r"(?:[一二三四五六七八九十]|\d+)楼"
ARRIVAL_PLACE = re.compile(FLOOR + r"[^。；，、]{0,12}(?:服务台|登记台|报到区|前台)")
DIRECTION = re.compile(r"哪里|哪儿|哪边|在哪|去哪|何处|几楼|几层|哪个|什么地方|怎么走|往哪|位置")
OUTSIDE_MATERIAL = re.compile(r"停车|充电桩|充电车位|无线网|wi-?fi|食堂|餐厅|地铁|公交|电梯|导航地址|急诊|住院|银行", re.IGNORECASE)
OTHER_DEPARTMENT = re.compile(r"眼科|皮肤科|耳鼻喉科|妇产科|骨科|神经科|肿瘤科")
SENTENCE_HINTS = {
    "arrival": r"报到|登记|候诊", "followup": r"复诊|报到", "waiting": r"候诊区|候诊|叫号|等候",
    "companion": r"监护人.{0,10}陪同|由监护人|陪护", "materials": r"携带|请准备|带上|需.{0,4}证件",
    "hours": r"接待时间|时段接待|周[一二三四五六日]|[:：]\d\d", "fee": r"金额|费用|挂号费",
    "invoice": r"票据|发票|收费窗口", "cancel_rule": r"两小时|边界|大于|不足", "rebook": r"重新预约|返还|已取消",
    "limit": r"同日同科|同一患者|一笔|一次", "book_guide": r"选|预览|确认|办理", "privacy": r"脱敏|本人|核验",
    "stock_rule": r"三十|临期|过期", "stock_storage": r"存放|标识|台账",
}


def sections(text, size=500):
    sentences = re.findall(r"[^。！？]+[。！？]?", text.replace("\n", ""))
    chunk = ""
    for sentence in sentences:
        if len(chunk) + len(sentence) > size and chunk:
            yield chunk
            chunk = ""
        while len(sentence) > size:
            yield sentence[:size]
            sentence = sentence[size:]
        chunk += sentence
    if chunk:
        yield chunk


def corpus():
    for path in sorted((BASE / "knowledge").glob("QF-K*.md")):
        _, header, body = path.read_text(encoding="utf-8").split("---", 2)
        meta = dict(tuple(piece.strip() for piece in line.split(":", 1))
                    for line in header.strip().splitlines())
        meta["aliases"] = meta["aliases"].split("|")
        for index, content in enumerate(sections(body.strip()), 1):
            yield Document(page_content=content, metadata={**meta, "file": path.name, "chunk": index})


def tokens(value):
    cleaned = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5]", "", value.lower())
    return Counter(cleaned[i:i+2] for i in range(len(cleaned) - 1))


class Index:
    def __init__(self):
        self.docs = list(corpus())
        self.vectors = [tokens(" ".join([d.metadata["title"], d.metadata["dept"],
                                        *d.metadata["aliases"], d.page_content])) for d in self.docs]
        frequencies = Counter(term for vector in self.vectors for term in vector)
        self.idf = {term: math.log(1 + (len(self.docs) - n + 0.5) / (n + 0.5))
                    for term, n in frequencies.items()}
        self.average_len = sum(map(lambda v: sum(v.values()), self.vectors)) / len(self.vectors)
        self.norms = [self.norm(v) for v in self.vectors]

    def norm(self, vector):
        return math.sqrt(sum((n * self.idf.get(term, 0)) ** 2 for term, n in vector.items())) or 1

    def eligible(self, doc, staff, day):
        m = doc.metadata
        return ((m["access"] == "public" or staff) and m["effective_date"] <= day
                and (not m["expires_on"] or day < m["expires_on"]))

    def search(self, query, dept=None, staff=False, mode="filtered", k=TOP_K):
        q = tokens(query)
        q_norm = self.norm(q)
        day = date.today().isoformat()
        rows = []
        for doc, terms, norm in zip(self.docs, self.vectors, self.norms):
            m = doc.metadata
            if not self.eligible(doc, staff, day):
                continue
            if mode == "filtered" and dept and m["dept"] not in (dept, "通用"):
                continue
            overlap = set(q).intersection(terms)
            cosine = sum(q[t] * terms[t] * self.idf[t] ** 2 for t in overlap) / q_norm / norm
            score = cosine
            if mode != "vector":
                length_weight = 1.2 * (0.25 + 0.75 * sum(terms.values()) / self.average_len)
                bm25 = sum(self.idf[t] * terms[t] * 2.2 / (terms[t] + length_weight) for t in overlap)
                phrase_match = max((len(a) for a in m["aliases"] if a in query), default=0)
                score = cosine + 0.035 * bm25 + 0.12 * phrase_match
            if mode == "filtered" and dept and m["dept"] == dept:
                score += 0.28 if score else 0
            if score:
                rows.append((score, doc))
        rows.sort(key=lambda hit: (-hit[0], hit[1].metadata["id"]))
        return rows[:k]

    def answer(self, query, staff=False):
        query = normalize(query)
        if OUTSIDE_MATERIAL.search(query) or OTHER_DEPARTMENT.search(query):
            return {"kind": "missing"}
        areas = departments(query)
        dept = areas[0] if len(areas) == 1 else None
        focus = knowledge_focus(query)
        if not areas and focus == "companion" and re.search(r"孩子|儿童|小朋友|宝宝", query):
            dept = "儿科"
        topic = FOCUS_TOPIC.get(focus)
        day = date.today().isoformat()
        candidates = [doc for doc in self.docs if (topic and doc.metadata["topic"] == topic)
                      or (not topic and any(alias in query for alias in doc.metadata["aliases"]))]
        authorized = [doc for doc in candidates if self.eligible(doc, staff, day)]
        if not authorized and any(doc.metadata["access"] == "staff" for doc in candidates):
            return {"kind": "forbidden"}
        available_areas = {doc.metadata["dept"] for doc in authorized}
        if not dept and len(available_areas) > 1 and "通用" not in available_areas:
            return {"kind": "clarify"}
        scope = ("通用", dept) if dept else ("通用",)
        allowed = {doc.metadata["id"] for doc in authorized if doc.metadata["dept"] in scope}
        # The inferred topic admits candidates even when no whole alias appears in the question.
        # Keep specific departments before general material, then rank by preference and corpus overlap.
        lexical = {doc.metadata["id"]: score for score,doc in self.search(query, dept, staff, k=len(self.docs))}
        hits = [(
            lexical.get(doc.metadata["id"], 0)
            + (2 if dept and doc.metadata["dept"] == dept else 0)
            + (4 if focus in TITLE_HINTS and re.search(TITLE_HINTS[focus], doc.metadata["title"]) else 0),
            doc,
        ) for doc in authorized if doc.metadata["id"] in allowed]
        hits.sort(key=lambda hit: (-hit[0], hit[1].metadata["id"]))
        if not hits:
            return {"kind": "missing"}

        selected = hits[0][1]
        m = selected.metadata
        excerpt = answer_excerpt(selected.page_content, query, focus,
                                 use_model=m["access"] == "public" and deepseek_qa.configured())
        citation = {key: m[key] for key in ("id","title","dept","effective_date","version","source","file","chunk")}
        citation["excerpt"] = excerpt
        return {"kind": "answer", "text": excerpt, "citation": citation, "department": dept}


def answer_excerpt(content, query, focus, use_model=False):
    sentences = re.findall(r"[^。！？]+[。！？]?", content)
    hint = SENTENCE_HINTS.get(focus)
    directions = focus in ("arrival", "followup") and DIRECTION.search(query)
    query_terms = set(tokens(query))

    def relevance(number):
        sentence = sentences[number]
        score = (4 if hint and re.search(hint, sentence) else 0) + min(3, len(query_terms.intersection(tokens(sentence))))
        if directions and ARRIVAL_PLACE.search(sentence) and re.search("报到|登记", sentence):
            score += 12
        if focus == "waiting" and "候诊区" in sentence:
            score += 6
        if focus == "privacy" and re.search(r"手机号|电话|证件号|身份证号|报告", query):
            if re.search(r"手机号|电话|证件号|身份证号|报告", sentence):
                score += 12
        if focus == "cancel_rule" and "两小时" in sentence:
            score += 8
        if focus == "rebook" and re.search(r"可以重新|同科室仍有可用号源", sentence):
            score += 8
        if focus != "cancel_rule" and re.match(r"示例|存档示例|若|遇到|如需", sentence):
            score -= 3
        return score

    # Select an answer-bearing anchor locally so a model suggestion cannot bury or remove it.
    ranked = sorted(range(len(sentences)), key=lambda i: (-relevance(i), i))
    if not ranked:
        return content
    anchor = ranked[0]
    if directions:
        local = [anchor] if relevance(anchor) >= 12 else ranked[:2]
    elif hint and relevance(anchor) > 0:
        local = [i for i in ranked if relevance(i) > 0][:2]
    else:
        local = list(range(min(3,len(sentences))))
    if use_model and len(local) > 1:
        indexes = deepseek_qa.choose_sentences(deepseek_qa.tags(query),
                                               [deepseek_qa.tags(sentence) for sentence in sentences])
        if indexes:
            useful = [i-1 for i in indexes if relevance(i-1) > 0 or not hint]
            if useful:
                local = list(dict.fromkeys([anchor,*useful,*local]))[:len(local)]
    return "".join(sentences[i] for i in local)


INDEX = Index()
retrieve = RunnableLambda(lambda request: INDEX.answer(request["query"], request.get("staff", False)))

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="重建知识库索引")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps([
        {"source": d.metadata, "characters": len(d.page_content), "content": d.page_content}
        for d in INDEX.docs
    ], ensure_ascii=False, indent=2), encoding="utf-8")
