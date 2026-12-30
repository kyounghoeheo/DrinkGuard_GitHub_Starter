import csv
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from ai.history import JOURNAL, RESULTS, append, latest, render
from ai.worker import Worker
from vision.metrics import Metrics


class HistoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "first"
        self.folder.mkdir()
        self.worker = Worker()
        self.addCleanup(self.worker.close)

    def start(self, event="one", folder=None):
        self.worker.start("test", event, ["TIP"], "CAM0", folder or self.folder)

    def rows(self):
        with (self.folder / RESULTS).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def test_final_once_and_original_folder(self):
        second = self.root / "second"
        second.mkdir()
        self.start()
        self.start("two", second)
        self.worker.finish(("test", "two"), "http_401")
        self.worker.finish(("test", "one"), level="L1", reason="손끝 접근", api_ms=50)
        self.worker.finish(("test", "one"), "stale")
        self.worker.close()
        row, = self.rows()
        self.assertEqual((row["status"], row["reason"], row["api_ms"]), ("done", "손끝 접근", "50"))
        self.assertEqual(latest(second / JOURNAL)[2][0]["error"], "http_401")
        self.assertIn("손끝 접근", render(self.root))

    def test_shutdown_and_truncated_line(self):
        self.start()
        self.assertIn("판독 중", render(self.root))
        self.worker.close()
        row, = self.rows()
        self.assertEqual(row["error"], "stopped")
        self.assertFalse(row["level"])
        with (self.folder / JOURNAL).open("a") as f:
            f.write('{"incomplete":')
        self.assertIn("stopped", render(self.root))

    def test_safe_output(self):
        self.start()
        self.worker.finish(("test", "one"), level="L0", images=["NOT_FOR_DISK"],
                           api_key="NOT_FOR_DISK", reason="=1+2", limitation="<script>alert(1)</script>")
        self.assertNotIn("NOT_FOR_DISK", (self.folder / JOURNAL).read_text(encoding="utf8"))
        self.assertNotIn("NOT_FOR_DISK", (self.folder / RESULTS).read_text(encoding="utf-8-sig"))
        self.assertEqual(self.rows()[0]["reason"], "'=1+2")
        self.assertNotIn("<script>", render(self.root))

    def test_preview_and_armed(self):
        append(self.folder, dict(source="CAM0", status="preview"))
        self.assertIn("미리보기만 실행", render(self.root))
        append(self.folder, dict(source="CAM0", status="armed"))
        self.assertIn("감지된 사건 없음", render(self.root))

    def test_save_error_does_not_abort_detection(self):
        self.start(folder=self.root / "missing")
        self.worker.finish(("test", "one"), "queue_full")
        self.assertTrue(self.worker.save_error)
        self.assertEqual(self.worker.snapshot()["events"][0]["status"], "failed")

    def test_same_timestamp(self):
        with patch("vision.metrics.datetime") as d:
            d.now.return_value.strftime.return_value = "20261228_160200_000000"
            folders = [Metrics("CAM0", 512, self.root).folder for _ in range(2)]
            self.assertNotEqual(*folders)

