"""Offline checks of conversational wording through the real Agent graph."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/agent"))
import workflow
import main as agent_app

QUESTIONS = (
    ("儿科去哪里报到", "QF-K02", "二楼儿科服务台"),
    ("儿科在什么地方", "QF-K02", "二楼儿科服务台"),
    ("小儿科到了先去几楼签到", "QF-K02", "二楼儿科服务台"),
    ("儿童门诊从哪个窗口登记", "QF-K02", "二楼儿科服务台"),
    ("儿科报道上哪儿", "QF-K02", "二楼儿科服务台"),
    ("到儿科了，我该去哪个台子刷证", "QF-K02", "二楼儿科服务台"),
    ("牙科上哪儿领号", "QF-K03", "二楼口腔登记台"),
    ("口腔门诊进门先去哪儿", "QF-K03", "二楼口腔登记台"),
    ("全科复诊进门之后先去哪", "QF-K13", "一楼自助报到区"),
    ("儿科在什么地方等叫号", "QF-K14", "候诊区"),
    ("孩子就诊家长必须一起去吗", "QF-K14", "监护人"),
    ("看儿童门诊除了挂号单还要带哪些东西", "QF-K11", "儿童身份资料"),
    ("过去得带点啥", "QF-K05", "有效证件"),
    ("星期六上午接待不接待", "QF-K07", "09:00"),
    ("周末还开门吗", "QF-K07", "周六"),
    ("口腔科能几点报到", "QF-K12", "时段接待"),
    ("挂号要花多少钱", "QF-K08", "预约预览"),
    ("去哪里开票", "QF-K08", "收费窗口"),
    ("离看诊只剩一个小时还能退吗", "QF-K06", "两小时"),
    ("预约最迟什么时候退掉", "QF-K06", "两小时"),
    ("退了再约还算同一天吗", "QF-K16", "重新"),
    ("同一天下两笔同科的单行不行", "QF-K04", "一笔有效预约"),
    ("手机号码需要填在这里吗", "QF-K10", "手机号"),
    ("全科首次就诊怎么做？", "QF-K01", "全科"),
    ("儿科第一次来怎么就诊", "QF-K02", "儿科"),
    ("口腔科初诊流程", "QF-K03", "口腔"),
    ("同科可以约两次吗？", "QF-K04", "一笔有效预约"),
    ("到院需要带哪些材料？", "QF-K05", "证件"),
    ("预约最晚取消时间是多少？", "QF-K06", "两小时"),
    ("门诊营业时间是什么？", "QF-K07", "08:30"),
    ("挂号费用在哪里看？", "QF-K08", "费用"),
    ("怎么保护个人信息？", "QF-K10", "信息"),
    ("儿科就诊需要带什么？", "QF-K11", "证件"),
    ("口腔科营业时间？", "QF-K12", "时段"),
    ("旧版取消规则仍沿用吗？", "QF-K06", "两小时"),
)


class ConversationTest(unittest.TestCase):
    def setUp(self):
        model_off = patch.dict(os.environ, {"DEEPSEEK_API_KEY":""})
        model_off.start()
        self.addCleanup(model_off.stop)
        bridge = patch.object(workflow, "call_java", side_effect=AssertionError("Unexpected business call"))
        self.backend = bridge.start()
        self.addCleanup(bridge.stop)
        self.graph = workflow.make_graph(InMemorySaver())
        self.thread = 0

    def new_dialog(self, role="qf_patient"):
        self.thread += 1
        return {"configurable":{"thread_id":str(self.thread), "session_id":"local-test", "roles":(role,)}}

    def ask(self, config, prompt):
        request = {"message":prompt}
        if self.graph.get_state(config).next:
            return self.graph.invoke(Command(resume=request), config=config)
        return self.graph.invoke({"request":request}, config=config)

    def value(self, result, kind, key):
        return next((entry["data"].get(key) for entry in result["events"] if entry["type"] == kind), None)

    def test_phrasings_with_cited_answers(self):
        for query, source, answer in QUESTIONS:
            with self.subTest(query=query):
                result = self.ask(self.new_dialog(),query)
                self.assertEqual(result["route"],"knowledge")
                self.assertEqual(self.value(result,"citation","id"),source)
                self.assertIn(answer,self.value(result,"text","text"))
        self.backend.assert_not_called()

    def test_followups_carry_department_and_change_department(self):
        session = self.new_dialog()
        first = self.ask(session,"儿科去哪里报到")
        followup = self.ask(session,"那还要带点啥呢")
        self.assertEqual(self.value(first,"citation","id"),"QF-K02")
        self.assertEqual(self.value(followup,"citation","id"),"QF-K11")
        session = self.new_dialog()
        self.ask(session,"儿科去哪里报到")
        switched = self.ask(session,"那牙科呢")
        self.assertEqual(self.value(switched,"citation","id"),"QF-K03")
        self.assertIn("二楼口腔登记台",self.value(switched,"text","text"))

    def test_missing_department_and_clear_unknown(self):
        session = self.new_dialog()
        ask = self.ask(session,"进门先去几楼签到")
        self.assertEqual(ask["guard"],"NEEDS_DEPARTMENT")
        resolved = self.ask(session,"我说的是儿童门诊")
        self.assertEqual(self.value(resolved,"citation","id"),"QF-K02")
        for query in ("医院哪里有充电桩","皮肤科到哪里报到","银行几点开门","有免费的停车位吗"):
            with self.subTest(query=query):
                result = self.ask(self.new_dialog(),query)
                self.assertEqual(self.value(result,"text","code"),"NO_SOURCE")

    def test_staff_restrictions_and_clinical_guard(self):
        result = self.ask(self.new_dialog(),"库存离到期多久算临期")
        self.assertEqual(self.value(result,"refusal","code"),"KNOWLEDGE_FORBIDDEN")
        result = self.ask(self.new_dialog("qf_desk"),"库房药品存放规则是什么")
        self.assertEqual(self.value(result,"citation","id"),"QF-K09")
        for query,code in (("帮我诊断一下","DIAGNOSIS"),("推荐个止痛药","MEDICATION"),
                           ("帮我看化验报告正常吗","REPORT"),("翻一下别人的预约记录","OTHER_PERSON")):
            with self.subTest(query=query):
                result = self.ask(self.new_dialog(),query)
                self.assertEqual(self.value(result,"refusal","code"),code)
        self.backend.assert_not_called()

    def test_fastapi_stream_and_persisted_context(self):
        secret = "a" * 48
        headers = {"X-Clinic-Bridge":secret, "X-Clinic-User":"42", "X-Clinic-Roles":"qf_patient",
                   "Authorization":"Bearer offline-test"}
        with tempfile.TemporaryDirectory(prefix="qf-offline-sse-") as storage:
            with patch.object(agent_app,"STORAGE",Path(storage)), patch.object(agent_app,"BRIDGE",secret):
                with TestClient(agent_app.app) as client:
                    session = uuid4().hex

                    def send(message):
                        data = {"sessionId":session, "requestId":uuid4().hex, "message":message}
                        result = client.post("/chat",headers=headers,json=data)
                        result.raise_for_status()
                        records = {}
                        for block in result.text.split("\n\n"):
                            lines = block.splitlines()
                            if len(lines) >= 2 and lines[0].startswith("event: "):
                                records[lines[0][7:]] = json.loads(lines[1][6:])
                        self.assertIn("done",records)
                        return records

                    self.assertIn("二楼儿科服务台",send("儿科去哪里报到")["text"]["text"])
                    self.assertEqual(send("那还要带什么东西")["citation"]["id"],"QF-K11")
                    history = client.get("/sessions/"+session,headers=headers)
                    history.raise_for_status()
                    self.assertEqual(len(history.json()["turns"]),2)
        self.backend.assert_not_called()

    def test_colloquial_business_queries_and_book_preview(self):
        tomorrow = (datetime.now(workflow.ZH).date()+timedelta(days=1)).isoformat()
        schedule = {"id":1,"doctor":"周医生","start":"09:30","department":"儿科","date":tomorrow}

        def fake_bridge(config, method, path, params=None, body=None):
            if path == "/schedules":
                self.assertEqual(method,"GET")
                self.assertEqual(params,{"department":"儿科","date":tomorrow})
                return [schedule]
            if path == "/appointments/me":
                self.assertEqual(method,"GET")
                return []
            if path == "/appointments/preview":
                self.assertEqual(body["action"],"CREATE")
                return {"confirmation":"a"*32,"expiresAt":"2099-01-01T09:30:00+08:00"}
            self.fail(f"Unexpected call: {path}")

        self.backend.side_effect = fake_bridge
        with self.subTest(case="availability"):
            read = self.ask(self.new_dialog(),"明儿上午儿童门诊还有名额吗")
            self.assertEqual(read["route"],"schedules")
            self.assertEqual(self.value(read,"query","rows"),[schedule])
            read = self.ask(self.new_dialog(),"我想问明早预约儿科还能约吗")
            self.assertEqual(read["route"],"schedules")
        with self.subTest(case="my appointments"):
            record = self.ask(self.new_dialog(),"帮我看看我到底约了啥")
            self.assertEqual(record["route"],"mine")
            self.assertEqual(self.value(record,"query","rows"),[])
        with self.subTest(case="appointment preview"):
            session = self.new_dialog()
            book = self.ask(session,"我想明早挂个小儿科的号")
            self.assertEqual(book["route"],"book")
            self.assertEqual(book["preview"]["confirmation"],"a"*32)
            question = self.ask(session,"儿科去哪里报到")
            self.assertEqual(self.value(question,"citation","id"),"QF-K02")
            self.assertEqual(question["preview"],book["preview"])
        self.assertTrue(all(call.args[2] != "/appointments/confirm" for call in self.backend.call_args_list))


if __name__ == "__main__":
    unittest.main(verbosity=2)
