"""Verify the model integration without a website, a real key, or network requests."""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from langgraph.checkpoint.memory import InMemorySaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source/agent"))
import deepseek_qa
from retrieval import INDEX
from workflow import make_graph


class DeepSeekIntegration(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DEEPSEEK_API_KEY":"test-fixture-only","QF_MODEL_NAME":""})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.requests = []

    def mock_api(self, answer, status=200):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(str(request.url), deepseek_qa.URL)
            self.assertEqual(request.headers["authorization"], "Bearer test-fixture-only")
            self.assertEqual(body["model"], "deepseek-flash")
            self.assertEqual(body["thinking"], {"type":"disabled"})
            self.assertLessEqual(body["max_tokens"], 96)
            self.assertFalse(body["stream"])
            self.assertNotIn("tools", body)
            self.requests.append(body)
            return httpx.Response(status,json={"choices":[{
                "finish_reason":"stop", "message":{"content":json.dumps(answer)}}]})
        client = httpx.Client(transport=httpx.MockTransport(handler))
        return patch.object(deepseek_qa.httpx, "Client", return_value=client)

    def test_single_source_is_targeted_without_original_text(self):
        query = "儿科首次就诊完整流程，包括报到地点。测试私有字串甲乙丙"
        with self.mock_api({"sentence_ids":[2]}):
            result = INDEX.answer(query)
        self.assertEqual(len(self.requests),1)
        self.assertEqual(result["citation"]["id"],"QF-K02")
        self.assertIn("二楼儿科服务台",result["text"])
        self.assertEqual(result["citation"]["excerpt"],result["text"])
        envelope = json.loads(self.requests[0]["messages"][1]["content"])
        self.assertIn("地点",envelope["focus"])
        self.assertEqual(set(envelope),{"focus","sentences"})
        allowed = {tag for tag,_ in deepseek_qa.TAG_PATTERNS}
        for row in envelope["sentences"]:
            self.assertEqual(set(row),{"n","tags"})
            self.assertIs(type(row["n"]),int)
            self.assertTrue(set(row["tags"]).issubset(allowed))
        self.assertNotIn("测试私有字串甲乙丙",self.requests[0]["messages"][1]["content"])
        self.assertNotIn("二楼儿科服务台",self.requests[0]["messages"][1]["content"])
        self.assertNotIn("QF-K02",self.requests[0]["messages"][1]["content"])

    def test_arbitrary_labels_are_filtered_at_api_boundary(self):
        with self.mock_api({"sentence_ids":[1]}):
            self.assertEqual(deepseek_qa.choose_sentences(
                ["地点","arbitrary private message"], [["地点","private corpus content"]]),[1])
        envelope = self.requests[0]["messages"][1]["content"]
        self.assertEqual(json.loads(envelope),{"focus":["地点"],"sentences":[{"n":1,"tags":["地点"]}]})

    def test_invalid_or_rate_limited_response_falls_back_once(self):
        query = "儿科首次就诊的流程是什么？"
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY":""}):
            baseline = INDEX.answer(query)
        with self.mock_api({"sentence_ids":[999],"text":"model-generated text"}):
            self.assertEqual(INDEX.answer(query),baseline)
        with self.mock_api({},status=429):
            self.assertEqual(INDEX.answer(query),baseline)
        self.assertEqual(len(self.requests),2)

    def test_stays_local_for_staff_only_clarification_and_no_source(self):
        with patch.object(deepseek_qa.httpx,"Client", side_effect=AssertionError("unexpected external call")):
            self.assertEqual(INDEX.answer("库房药品存放规则是什么？")["kind"],"forbidden")
            self.assertEqual(INDEX.answer("库房药品存放规则是什么？",staff=True)["citation"]["id"],"QF-K09")
            self.assertEqual(INDEX.answer("首次就诊流程？")["kind"],"clarify")
            self.assertEqual(INDEX.answer("停车场能不能给新能源汽车充电？")["kind"],"missing")

    def test_paraphrases_and_cancel_question_are_recognized_offline(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY":""}):
            self.assertEqual(INDEX.answer("我头一次去牙科要怎么报到？")["citation"]["id"],"QF-K03")
            graph = make_graph(InMemorySaver())
            result = graph.invoke({"request":{"message":"预约最晚什么时候能退号？"}}, config={
                "configurable":{"thread_id":"test:offline","session_id":"offline-test","roles":("qf_patient",)}})
        self.assertEqual(result["route"],"knowledge")
        self.assertEqual(result["events"][-1]["data"]["id"],"QF-K06")
        self.assertIsNone(result.get("preview"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
