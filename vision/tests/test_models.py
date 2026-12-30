import unittest
from unittest.mock import patch

from ai.client import chat, Failure, MODEL, EXAONE
from ai.worker import Worker
from ai.compare import cases


class Models(unittest.TestCase):
    @patch("ai.client.request")
    def test_final_content_only(self, req):
        req.return_value = {"choices":[{"message":{"content":"prefix</think>\nOK",
                                                   "reasoning":"unused"}}]}
        self.assertEqual(chat("test", ["abc"]*6, model=EXAONE), "OK")
        body = req.call_args.args[1]
        self.assertEqual(body["model"], EXAONE)
        self.assertGreaterEqual(body["max_tokens"],1024)
        self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(len(body["messages"][0]["content"]), 7)
        chat("test")
        self.assertEqual(req.call_args.args[1]["model"], MODEL)
        self.assertNotIn("chat_template_kwargs",req.call_args.args[1])

    @patch("ai.client.request")
    def test_truncated_or_empty(self, req):
        for response, code in [({"message":{"content":"","reasoning":"unused"}},"empty_response"),
                               ({"finish_reason":"length"},"token_limit"),
                               ({"message":{"content":"<think>partial"}},"incomplete_response")]:
            req.return_value={"choices":[response]}
            with self.assertRaisesRegex(Failure,code):
                chat("test",model=EXAONE,thinking=True)

    def test_worker_model_name(self):
        w=Worker(model=EXAONE)
        self.addCleanup(w.close)
        w.start("s","a",["TIP"],"SIMULATED")
        self.assertEqual(w.snapshot()["events"][0]["model"],EXAONE)

    def test_six_frames(self):
        samples=list(cases())
        self.assertEqual(len(samples),8)
        for name, action, offsets, images in samples:
            self.assertEqual(len(images),6)
            self.assertEqual(len(set(offsets)),6)
            self.assertEqual(sorted(offsets),offsets)


    def test_unknown_alias_requires_unknown_level(self):
        import json
        from ai.schema import parse
        data = dict(action="UNKNOWN", level="UNKNOWN", reason="dark",
                    limitation="no view", evidence_frames=[])
        self.assertEqual(parse(json.dumps(data))["action"], "UNOBSERVABLE")
        data["level"] = "L0"
        with self.assertRaises(Failure):
            parse(json.dumps(data))

    def test_failed_cases_in_denominator(self):
        from ai.compare import summarize
        rows = [dict(model=m, status="failed", action_match=0, level_match=0,
                     expected_level="L2", api_ms=10) for m in [MODEL,EXAONE]]
        for stats in summarize(rows):
            self.assertEqual(stats["total"],1)
            self.assertEqual(stats["valid"],0)
            self.assertEqual(stats["l2_missed"],1)
