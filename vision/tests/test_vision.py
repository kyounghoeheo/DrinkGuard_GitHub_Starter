import csv
import unittest
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from unittest.mock import patch

# Preserve the starter's dependency-free fixture checks on machines without vision packages.
try:
    from importlib.util import find_spec

    import numpy as np

    if not all(find_spec(name) for name in ("PIL", "cv2")):
        raise ImportError("Missing vision dependencies")
except ImportError as exc:
    raise unittest.SkipTest("Install vision/requirements.txt for vision tests") from exc

from vision.camera import latest, open_camera
from vision.demo import sample
from vision.geometry import measure, relative, rim_box
from vision.metrics import Metrics
from vision.report import report
from vision.state import Limits, Monitor, Reading

DEFAULTS = Limits()


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.m = Monitor()

    def step(self, t, phase=5, missing=False, limits=DEFAULTS):
        f, c, h = sample(phase)
        return self.m.step(f.shape, [] if missing else c, h, t, limits)[0]

    def test_phases(self):
        states = {self.step(i / 30, i / 30).state for i in range(300)}
        self.assertEqual(states, {"UNKNOWN", "BRIEF", "CLEAR", "NEAR", "COVER"})

    def test_time_boundary(self):
        for fps in [5, 15, 30, 60]:
            self.m = Monitor()
            for i in range(int(0.4 * fps)):
                self.assertEqual(self.step(i / fps).state, "BRIEF")
            self.assertEqual(self.step(0.4).state, "COVER")
            self.assertEqual(self.step(0.5, 1).state, "CLEAR")

    def test_discontinuous_input(self):
        self.step(0)
        self.assertEqual(self.step(0.9).state, "BRIEF")

    def test_threshold_reset(self):
        self.step(0)
        self.assertEqual(self.step(0.4, limits=Limits(area=90)).state, "BRIEF")
        self.assertEqual(self.step(0.6).state, "BRIEF")

    def test_hand_blocks_detector(self):
        self.step(0)
        self.assertEqual(self.step(0.1, missing=True).mode, "HOLD")
        self.assertEqual(self.step(0.4, missing=True).state, "COVER")
        self.assertEqual(self.step(0.501, missing=True).state, "UNKNOWN")
        self.assertEqual(self.step(0.55).state, "BRIEF")

    def test_lost_without_overlap(self):
        self.step(0, 1)
        self.assertEqual(self.step(0.1, 1, True).state, "UNKNOWN")

    def test_fixed_and_corrected(self):
        box = (380, 219, 580, 486)
        rim = (399, 230, 570, 270)
        self.m.fix(box, rim)
        self.assertEqual(self.step(0, missing=True).mode, "MANUAL")
        self.assertEqual(self.step(0.1, missing=True).rim, rim)
        self.m = Monitor()
        self.m.correct(box, rim)
        self.assertEqual(self.step(0.2).mode, "ADJUST")
        self.assertEqual(
            rim_box((390, 219, 590, 486), relative(box, rim)), (409, 230, 580, 270)
        )

    def test_no_cup_and_multiple(self):
        _, cups, hands = sample(1)
        for c in ([], cups * 2):
            self.assertEqual(
                self.m.step((540, 960, 3), c, hands, 1, Limits())[0].state, "UNKNOWN"
            )

    def test_mask_union(self):
        mask = np.full((60, 60), 255, np.uint8)
        self.assertEqual(measure((0, 0, 50, 50), mask)[:2], (0.0, 100.0))
        self.assertEqual(measure((0, 0, 50, 50), mask * 0)[:2], (None, 0.0))

    def test_latest_only(self):
        q = Queue(1)
        latest(q, 1)
        latest(q, 2)
        self.assertEqual(q.get_nowait(), 2)

    @patch("vision.camera.cv2.VideoCapture")
    def test_camera_error_releases(self, capture):
        capture.return_value.isOpened.return_value = False
        with self.assertRaises(RuntimeError):
            open_camera(0)
        capture.return_value.release.assert_called()

    def test_log_and_report(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for source in ("SIMULATED", "CAM0"):
                m = Metrics(source, 416, root)
                for case, valid, result in [
                    ("지속 가림", True, "PASS"),
                    ("옆 통과", True, "FALSE_ALARM"),
                    ("컵만", False, "INVALID"),
                ]:
                    m.begin(case, "유리잔", "밝음", "AUTO", Limits())
                    m.update(
                        Reading(state="COVER"), True, True, 13, (540, 960), Limits()
                    )
                    self.assertEqual(m.finish(valid), result)
                m.close()
                self.assertTrue((m.folder / "summary.csv").exists())
            with report(root).open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 3)
            self.assertEqual({r["source"] for r in rows}, {"CAM0"})
            self.assertEqual(sum(int(r["invalid"]) for r in rows), 1)

    def test_ui_dry_run(self):
        import tkinter as tk
        from types import SimpleNamespace

        from vision.ui import Dashboard

        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Requires Tk desktop")
        root.withdraw()
        with TemporaryDirectory() as tmp:
            app = Dashboard(root, True, out=Path(tmp), autostart=False)
            try:
                app.start()
                root.update_idletasks()
                app.show(0, *sample(1))
                app.transform = (0, 0, 960, 540, 960, 540)
                app.select("cup")
                app.press(SimpleNamespace(x=580, y=486))
                app.release(SimpleNamespace(x=380, y=219))
                app.show(0.1, *sample(5))
                self.assertEqual(app.item.mode, "MANUAL")
                app.trial()
                app.show(0.2, *sample(5))
                app.show(0.6, *sample(5))
                app.end(True)
                self.assertEqual(app.log.last_row["result"], "FALSE_ALARM")
                app.reset()
                app.show(0.9, *sample(9))
                self.assertEqual(app.item.state, "UNKNOWN")
                app.fail("시험 종료")
                self.assertFalse(app.active)
            finally:
                app.close()

    def test_unseen_hand_not_pass(self):
        with TemporaryDirectory() as tmp:
            m = Metrics("CAM0", 416, Path(tmp))
            m.begin("옆 통과", "머그컵", "밝음", "AUTO", Limits())
            m.update(Reading(state="UNKNOWN"), True, False, 13, (540, 960), Limits())
            m.update(Reading(state="CLEAR"), False, True, 13, (540, 960), Limits())
            self.assertEqual(m.finish(), "UNVERIFIED")
            m.close()

    def test_automatic_position_requires_detection_and_confirmation(self):
        with TemporaryDirectory() as tmp:
            m = Metrics("CAM0", 416, Path(tmp))
            for found, confirmed in [(False, True), (True, False), (True, True)]:
                m.begin("컵만", "소주잔", "밝음", "AUTO", Limits())
                m.update(Reading(state="CLEAR"), False, found, 13, (540, 960), Limits())
                self.assertEqual(
                    m.finish(True, confirmed), "PASS" if found and confirmed else "MISS"
                )
            m.close()

    def test_demo_excluded_and_interrupted_trial_invalid(self):
        with TemporaryDirectory() as tmp:
            m = Metrics("SIMULATED", 416, Path(tmp))
            m.begin("컵만", "소주잔", "밝음", "AUTO", Limits())
            m.close()
            self.assertEqual(m.last_row["result"], "INVALID")
            self.assertIsNone(report(Path(tmp)))
