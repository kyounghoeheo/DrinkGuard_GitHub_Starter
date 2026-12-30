import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch, Mock

import requests
import numpy as np

from ai.client import request, Failure
from ai.schema import parse
from ai.events import serve
from ai.worker import Worker
from vision.packet import Packets
from vision.state import Reading

RESULT = dict(level="L2", action="DROP_LIKE", reason="손끝이 벌어짐",
              evidence_frames=[3, 5], limitation="물체 식별 어려움")


class AiTests(unittest.TestCase):
    def test_parse(self):
        result = parse(json.dumps(dict(RESULT, extra="not allowed")))
        self.assertNotIn("extra", result)
        self.assertIn("미확인", result["limitation"])
        for change in (dict(level="L0"), dict(action="OTHER"),
                       dict(evidence_frames=[0, 1]), dict(evidence_frames=[1, 7]),
                       dict(evidence_frames=[2, 2]), dict(evidence_frames=[3])):
            with self.assertRaises(Failure):
                parse(json.dumps({**RESULT, **change}))
        with self.assertRaises(Failure):
            parse("not JSON")

    @patch("ai.client.credential", return_value="test")
    @patch("ai.client.requests.request")
    @patch("ai.client.sleep")
    def test_retry(self, sleep, send, key):
        send.return_value.status_code = 401
        with self.assertRaisesRegex(Failure, "http_401"):
            request("/models")
        self.assertEqual(send.call_count, 1)
        send.side_effect = [requests.Timeout(), Mock(status_code=200, json=lambda: {})]
        self.assertEqual(request("/models"), {})
        self.assertEqual(send.call_count, 3)
        self.assertFalse(send.call_args.kwargs["allow_redirects"])

    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.frame = np.full((240,320,3), 120, np.uint8)
        self.worker = Worker(lambda *_: json.dumps(RESULT), capacity=1)
        self.addCleanup(self.worker.close)
        self.p = Packets(Path(self.tmp.name), "SIMULATED", worker=self.worker)

    def feed(self, i):
        z = Reading("CLEAR", "LOCK_AUTO", (100,100,200,220), (100,100,200,120),
                    actions=("DROP",) if i == 5 else ())
        self.frame[100:120] = i
        self.p.update(i / 10, self.frame, z)

    def test_pending_complete_and_view(self):
        for i in range(6):
            self.feed(i)
        before = self.worker.snapshot()["events"][0]
        self.assertEqual(before["status"], "pending")
        for i in range(6,13):
            self.feed(i)
        self.worker.jobs.join()
        self.worker.observe(self.p.session, "lost")
        snap = self.worker.snapshot()
        self.assertEqual(snap["view"], "lost")
        row, = snap["events"]
        self.assertEqual(row["event_id"], before["event_id"])
        self.assertEqual(row["level"], "L2")
        self.assertNotIn("images", json.dumps(snap)+self.p.path.read_text())

    def test_failure_retains_local(self):
        self.worker.infer = Mock(side_effect=Failure("http_401"))
        for i in range(13):
            self.feed(i)
        self.worker.jobs.join()
        row, = self.worker.snapshot()["events"]
        self.assertEqual(row["local_actions"], ["DROP"])
        self.assertEqual(row["error"], "http_401")
        self.assertIsNone(row["level"])

    def test_incomplete(self):
        for i in range(6):
            self.feed(i)
        self.p.close()
        row, = self.worker.snapshot()["events"]
        self.assertEqual(row["error"], "insufficient_frames")

    def test_out_of_order(self):
        for eid in "ab":
            self.worker.start("s",eid,["TIP"],"CAM0")
        self.worker.finish(("s","b"),level="L1")
        self.worker.finish(("s","a"),level="L2")
        self.worker.finish(("s","b"),"stale")
        self.assertEqual([x["level"] for x in self.worker.snapshot()["events"]], ["L2","L1"])

    def test_snapshot(self):
        server = serve(self.worker, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/events"
        self.assertEqual(requests.get(url, timeout=3).json()["events"], [])
        self.assertEqual(requests.get(url, headers={"Origin":"https://example.org"}, timeout=3).status_code, 403)

    def test_block_camera_face(self):
        self.p.source = "CAM0"
        self.worker.face = Mock()
        self.worker.face.empty.return_value = False
        self.worker.face.detectMultiScale.return_value = [(1,2,3,4)]
        self.worker.infer = Mock()
        for i in range(13):
            self.feed(i)
        self.worker.jobs.join()
        self.worker.infer.assert_not_called()
        self.assertEqual(self.worker.snapshot()["events"][0]["error"], "face_detected")

    def test_blocking_model_does_not_block_capture(self):
        entered, release = Event(), Event()
        def infer(*args):
            entered.set()
            release.wait(4)
            return json.dumps(RESULT)
        self.worker.infer = infer
        self.addCleanup(release.set)
        for i in range(13):
            self.feed(i)
        self.assertTrue(entered.wait(2))
        for eid in ["second", "third"]:
            self.worker.start("s",eid,["DROP"],"CAM0")
            self.worker.submit(json.dumps(dict(session_id="s",event_id=eid)))
        self.assertEqual(self.worker.snapshot()["events"][-1]["error"], "queue_full")
        self.worker.close()
        release.set()
        self.worker.jobs.join()
        self.assertTrue(all(row["status"]=="failed" for row in self.worker.snapshot()["events"]))

