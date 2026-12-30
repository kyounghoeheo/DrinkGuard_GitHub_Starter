import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

try:
    import cv2
    import numpy as np
except ImportError as exc:
    raise unittest.SkipTest("Install vision requirements") from exc
from vision.actions import Actions, Vessel
from vision.demo import sample
from vision.metrics import Metrics
from vision.state import Limits, Monitor, Reading

RIM = (100, 100, 200, 120)


def pose(x, y, gap=8, shift=0):
    h = np.tile([140 + shift, 44], (21, 1)).astype(np.int32)
    h[0] = (140 + shift, 20)
    h[5] = (116 + shift, 44)
    h[17] = (164 + shift, 44)
    h[4] = (x - gap // 2, y)
    h[8] = (x + gap // 2, y)
    return h


class ActionTests(unittest.TestCase):
    def test_tip_without_area_threshold(self):
        a = Actions()
        a.update([pose(150, 85)], RIM, 0)
        self.assertIn("TIP", a.update([pose(150, 108)], RIM, 0.07))
        self.assertFalse(a.update([pose(150, 108)], RIM, 0.15))

    def test_static_and_side_do_not_enter(self):
        a = Actions()
        for i in range(10):
            self.assertFalse(a.update([pose(150, 110), pose(55, 90 + i)], RIM, i / 15))

    def test_release_after_pinch(self):
        a = Actions()
        for i, y in enumerate([65, 72, 85, 104]):
            a.update([pose(150, y)], RIM, i * 0.07)
        self.assertIn("DROP", a.update([pose(150, 108, 38)], RIM, 0.3))

    def test_no_release_from_other_hand_or_lost_track(self):
        a = Actions()
        for i, y in enumerate([65, 72, 85, 104]):
            a.update([pose(150, y)], RIM, i * 0.07)
        self.assertNotIn("DROP", a.update([pose(150, 110, 38, 230)], RIM, 0.3))
        self.assertNotIn("DROP", a.update([pose(150, 110, 38)], RIM, 1.2))

    def test_lock_survives_missing_and_extra_cups(self):
        m = Monitor()
        f, c, h = sample(1)
        self.assertFalse(m.arm(f, Reading()))
        m.fix(c[0][0], RIM)
        item, _ = m.step(f.shape, c, h, 0, Limits())
        self.assertTrue(m.arm(f, item))
        for i, cups in enumerate([[], c * 2, [((1, 2, 20, 70), 0.9)]]):
            z, _ = m.step(f.shape, cups, [], i + 1, Limits(), f)
            self.assertEqual((z.mode, z.rim), ("LOCK_MANUAL", RIM))

    def test_temporary_dip(self):
        f, c, h = sample(5)
        m = Monitor()
        it, _ = m.step(f.shape, c, [], 0, Limits())
        m.arm(f, it)
        with patch("vision.state.measure") as measure:
            for t, area in [(0, 25), (0.15, 25), (0.29, 25), (0.35, 9.4), (0.42, 25)]:
                measure.return_value = 0, area, None
                it, _ = m.step(f.shape, [], h, t, Limits())
            self.assertEqual(it.state, "COVER")
            measure.return_value = 0, 2, None
            it, _ = m.step(f.shape, [], h, 0.5, Limits())
            self.assertEqual(it.state, "BRIEF")

    def test_second_container(self):
        frame = np.zeros((200, 300, 3), np.uint8)
        v = Vessel(frame, RIM)
        self.assertFalse(v.check(frame, [((95, 99, 230, 199), 0.9)], 0))
        self.assertEqual(v.check(frame, [((10, 15, 155, 96), 0.9)], 0.1), "OBJECT")
        self.assertFalse(v.check(frame, [], 0.5))
        cv2.rectangle(frame, (36, 35), (150, 99), (250, 250, 250), -1)
        self.assertEqual(v.check(frame, [], 0.6), "SHAPE")

    def test_three_actions_demo(self):
        m = Monitor()
        f, c, h = sample(0, True)
        item, _ = m.step(f.shape, c, h, 0, Limits())
        self.assertTrue(m.arm(f, item))
        hits = set()
        for i in range(180):
            f, c, h = sample(i / 15, True)
            item, _ = m.step(f.shape, c, h, i / 15, Limits(), f)
            hits.update(item.actions)
        self.assertEqual(hits, {"TIP", "DROP", "POUR"})

    def test_action_metrics(self):
        with TemporaryDirectory() as p:
            m = Metrics("SIMULATED", 416, Path(p))
            for scene, expected in [
                ("손끝 진입", "PASS"),
                ("집어 놓기", "MISS"),
                ("옆 통과", "FALSE_ALARM"),
            ]:
                m.begin(scene, "머그컵", "밝음", "LOCK_AUTO", Limits())
                m.update(
                    Reading(state="BRIEF", actions=("TIP",), mode="LOCK_AUTO"),
                    True,
                    False,
                    12,
                    (480, 640),
                    Limits(),
                )
                self.assertEqual(m.finish(), expected)
            m.close()
            with (m.folder / "summary.csv").open(encoding="utf-8-sig") as src:
                self.assertEqual(next(csv.DictReader(src))["tip_events"], "3")

    def test_dashboard_return_and_privacy(self):
        import tkinter as tk

        from vision.ui import Dashboard

        try:
            r = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk desktop required")
        r.withdraw()
        with TemporaryDirectory() as tmp:
            a = Dashboard(r, True, out=Path(tmp), autostart=False)
            try:
                a.start()
                a.show(0, *sample(1))
                a.private.set(True)
                a.toggle()
                self.assertTrue(a.monitor.locked)
                self.assertEqual(a.cover.winfo_manager(), "place")
                a.reset()
                self.assertTrue(a.monitor.locked)
                a.toggle()
                self.assertIsNone(a.monitor.locked)
                self.assertFalse(a.cover.winfo_manager())
            finally:
                a.close()

    def test_profile_separates_preview_and_away(self):
        with TemporaryDirectory() as tmp:
            m = Metrics("CAM0", 416, Path(tmp))
            for idx, mode in enumerate(
                ["AUTO", "AUTO", "LOCK_AUTO", "LOCK_AUTO", "LOCK_AUTO"]
            ):
                m.update(
                    Reading(
                        mode=mode,
                        capture_fps=30,
                        yolo_ms=21 if idx < 3 else None,
                        hand_ms=10,
                    ),
                    False,
                    False,
                    33,
                    (480, 640),
                    Limits(),
                    now=idx * 0.1,
                )
            m.close()
            with (m.folder / "performance.csv").open(encoding="utf-8-sig") as f:
                data = list(csv.DictReader(f))
            self.assertEqual([row["phase"] for row in data], ["PREVIEW", "AWAY"])
            self.assertEqual(data[1]["yolo_calls_shown"], "1")
            self.assertEqual(float(data[1]["processed_fps"]), 10)

    def test_stream_uses_lock_and_releases(self):
        import time
        from unittest.mock import MagicMock

        from vision.camera import Stream

        f = sample(1)[0]
        cap = MagicMock()

        def read():
            time.sleep(0.01)
            return True, f

        cap.read.side_effect = read
        with (
            patch("vision.camera.open_camera", return_value=(cap, f)),
            patch("vision.detectors.Detectors") as model,
        ):
            detector = model.return_value
            detector.infer.return_value = ([], [])
            detector.timings = (10.0, 5.0)
            detector.containers = []
            stream = Stream(0, 416)
            try:
                stream.results.get(timeout=3)
                stream.locked.set()
                for _ in range(3):
                    stream.results.get(timeout=3)
                self.assertTrue(detector.infer.call_args.args[-1])
            finally:
                stream.close()
            cap.release.assert_called_once()
            detector.close.assert_called_once()
