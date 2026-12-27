"""Check generated answers, local crowding, and the external request boundary."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/agent"))
import deepseek_qa
import main as agent_app
from main import Turn
import workflow


class GeneralAnswerTest(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {"DEEPSEEK_API_KEY":"offline-general-fixture"})
        environment.start()
        self.addCleanup(environment.stop)
        service = patch.object(workflow, "call_java", side_effect=AssertionError("Unexpected business call"))
        self.service = service.start()
        self.addCleanup(service.stop)
        self.graph = workflow.make_graph(InMemorySaver())
        self.calls = []
        self.counter = 0

    def session(self):
        self.counter += 1
        return {"configurable":{"thread_id":f"general-{self.counter}", "session_id":"general-test", "roles":("qf_patient",)}}

    def send(self, session, message, share=False):
        return self.graph.invoke({"request":{"action":"message", "message":workflow.redact(message),
            "share_with_deepseek":share}}, config=session)

    def data(self, result, kind="text"):
        return next(item["data"] for item in result["events"] if item["type"] == kind)

    def mock_model(self, text, status=200):
        def simulate(request):
            self.assertEqual(str(request.url), deepseek_qa.URL)
            self.assertEqual(request.headers["authorization"], "Bearer offline-general-fixture")
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "deepseek-flash")
            self.assertEqual(payload["thinking"], {"type":"enabled"})
            self.assertEqual(payload["reasoning_effort"], "low")
            self.assertNotIn("tools",payload)
            self.calls.append(payload)
            return httpx.Response(status,json={"choices":[{"finish_reason":"stop",
                "message":{"content":text,"reasoning_content":"not part of the public answer"}}]})
        client = httpx.Client(transport=httpx.MockTransport(simulate))
        return patch.object(deepseek_qa.httpx,"Client",return_value=client)

    def test_general_generation_is_not_limited_to_corpus(self):
        prompt = "用通俗话讲讲二分查找"
        reply = "二分查找先看有序列表的中点，再把候选范围缩小一半。"
        with self.mock_model(reply):
            result = self.send(self.session(),prompt,share=True)
        self.assertEqual(result["intent"],"general")
        self.assertEqual(self.data(result),{"provider":"deepseek","text":reply})
        self.assertEqual(self.calls[0]["messages"][-1],{"role":"user","content":prompt})
        self.assertFalse(any(e["type"]=="citation" for e in result["events"]))
        self.service.assert_not_called()

    def test_explicit_writing_request_uses_model_even_with_clinic_keywords(self):
        prompt = "请帮我写一封关于挂号费用的反馈邮件"
        with self.mock_model("您好，我想了解费用的展示方式。感谢您的说明。"):
            result = self.send(self.session(),prompt,share=True)
        self.assertEqual(self.data(result)["provider"],"deepseek")
        self.assertEqual(len(self.calls),1)
        self.service.assert_not_called()

    def test_common_cause_question_does_not_trigger_medical_guard(self):
        with self.mock_model("先检查冰箱温控是否合适、门封是否漏气。"):
            result = self.send(self.session(),"冰箱不制冷是什么原因",share=True)
        self.assertEqual(self.data(result)["provider"],"deepseek")
        self.assertEqual(len(self.calls),1)

    def test_no_consent_and_sensitive_prompts_never_send_text(self):
        blocked = ("我的手机号是13812345678，帮我写个便签", "我的号码是 138-1234-5678，给我写个便签",
                   "我叫李某，帮我写封邮件", "我发烧了给我写个提醒")
        with patch.object(deepseek_qa.httpx,"Client",side_effect=AssertionError("unexpected outgoing request")):
            ordinary = self.send(self.session(),"请用通俗话解释二分查找",share=False)
            self.assertEqual(self.data(ordinary)["code"],"NO_SOURCE")
            for message in blocked:
                with self.subTest(message=message):
                    self.assertEqual(self.data(self.send(self.session(),message,share=True),"refusal")["code"],
                                     "DEEPSEEK_SENSITIVE")
            refusal = self.send(self.session(),"帮我解读这份化验报告",share=True)
            self.assertEqual(self.data(refusal,"refusal")["code"],"REPORT")
        self.service.assert_not_called()

    def test_model_only_receives_current_opted_in_message(self):
        session = self.session()
        self.send(session,"一个以前没有同意外发的普通提问")
        with self.mock_model("可以先写出目的，再列出三件准备事项。"):
            result = self.send(session,"怎么准备竞赛演讲",share=True)
        self.assertEqual(self.data(result)["provider"],"deepseek")
        messages = self.calls[0]["messages"]
        self.assertEqual(len(messages),2)
        self.assertEqual(messages[1]["content"],"怎么准备竞赛演讲")

    def test_stream_exposes_model_only_for_explicit_opt_in(self):
        bridge_key = "b" * 40
        headers = {"X-Clinic-Bridge":bridge_key,"X-Clinic-User":"42","X-Clinic-Roles":"qf_patient",
                   "Authorization":"Bearer offline-test"}
        answer = "借助有序数据，可以每次舍弃一半候选项。"
        with tempfile.TemporaryDirectory(prefix="qf-general-test-") as directory, \
                patch.object(agent_app,"BRIDGE",bridge_key), patch.object(agent_app,"STORAGE",Path(directory)):
            with TestClient(agent_app.app) as client, self.mock_model(answer):
                body = {"sessionId":uuid4().hex,"requestId":uuid4().hex,"message":"解释二分查找"}
                local = client.post("/chat",headers=headers,json=body)
                self.assertEqual(local.status_code,200)
                self.assertIn('"code":"NO_SOURCE"',local.text)
                self.assertEqual(self.calls,[])
                online = client.post("/chat",headers=headers,json={**body,"requestId":uuid4().hex,"shareWithDeepSeek":True})
                self.assertEqual(online.status_code,200)
                self.assertIn('"provider":"deepseek"',online.text)
                self.assertIn(answer,online.text)
                self.assertIn("event: done",online.text)
        self.assertEqual(len(self.calls),1)

    def test_model_failure_and_unsafe_output_are_reported(self):
        for text,status in (("",429),("我可以帮你诊断并给出治疗方案。",200)):
            with self.subTest(status=status):
                with self.mock_model(text,status):
                    result = self.send(self.session(),"讲讲二分查找",share=True)
                self.assertEqual(self.data(result)["code"],"DEEPSEEK_UNAVAILABLE")
                self.assertNotIn("provider",self.data(result))
        for bad in ("true",1):
            with self.assertRaises(ValidationError):
                Turn(sessionId="session1",requestId="request1",message="示例",shareWithDeepSeek=bad)

    def test_crowding_uses_local_schedule_and_handles_date_followup(self):
        tomorrow = (datetime.now(workflow.ZH).date()+timedelta(days=1)).isoformat()
        rows = [{"id":7,"department":"儿科","start":"09:00","capacity":10,"remaining":2},
                {"id":8,"department":"儿科","start":"14:00","capacity":14,"remaining":8}]

        def java(config,method,path,params=None,body=None):
            self.assertEqual((method,path,params),("GET","/schedules",{"department":"儿科","date":tomorrow}))
            return rows

        self.service.side_effect = java
        with patch.object(deepseek_qa.httpx,"Client",side_effect=AssertionError("unexpected model call")):
            session = self.session()
            overview = self.send(session,"儿科一般人多不多",share=True)
            self.assertIn("没有平时的平均客流",self.data(overview)["text"])
            self.service.assert_not_called()
            result = self.send(session,"明天呢",share=True)
            self.assertIn("还剩 10 个可预约号",self.data(result)["text"])
            self.assertIn("14:00",self.data(result)["text"])
            self.assertIn("实际等待时间",self.data(result)["text"])
            self.assertNotIn("provider",self.data(result))
            self.assertEqual(self.data(result,"query")["rows"],rows)
            exact = self.send(self.session(),"明天儿科人多不多",share=True)
            self.assertEqual(exact["route"],"crowding")

    def test_crowding_without_schedules_does_not_invent_visitors(self):
        self.service.side_effect = None
        self.service.return_value = []
        result = self.send(self.session(),"明天人多不多",share=True)
        self.assertIn("没有查到",self.data(result)["text"])
        self.assertIn("没有这个时段的现场客流数据",self.data(result)["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
