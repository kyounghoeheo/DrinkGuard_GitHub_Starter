import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from vision.actions import Actions, Vessel
from vision.demo import sample
from vision.metrics import Metrics
from vision.packet import Packets, validate_local
from vision.position import Position
from vision.report import summarize_packets
from vision.state import Limits, Monitor, Reading

BOX = (100, 100, 200, 220)
RIM = (100, 100, 200, 120)


def frame():
    im = np.zeros((240, 320, 3), np.uint8)
    im[100:220, 100:200] = 240
    return im


class TestV3(unittest.TestCase):
    def test_demo_end_to_end(self):
        with TemporaryDirectory() as tmp:
            m = Monitor()
            f, c, h = sample(0, True)
            self.assertTrue(m.arm(f, m.step(f.shape, c, h, 0, Limits())[0]))
            sent = []

            def sink(wire):
                validate_local(wire)
                sent.append(json.loads(wire))

            p = Packets(Path(tmp), "SIMULATED", sink)
            for i in range(180):
                f, c, h = sample(i / 15, True)
                z, _ = m.step(f.shape, c, h, i / 15, Limits(), f)
                p.update(i / 15, f, z, bool(h))
            p.close()
            self.assertTrue(
                {"TIP", "DROP", "POUR"}.issubset(
                    {a for row in sent for a in row["actions"]}
                )
            )
            for row in sent:
                self.assertEqual(len(row["images"]), 6)
                self.assertEqual(row["offset_ms"][2], 0)
                self.assertNotIn("level", row)
            self.assertNotIn("images", p.path.read_text())
            self.assertFalse(p.history)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)

    def test_end_and_restart(self):
        with TemporaryDirectory() as tmp:
            p = Packets(Path(tmp), "CAM0")
            z = Reading("CLEAR", "LOCK_AUTO", BOX, RIM, actions=("TIP",))
            p.update(0, frame(), z)
            p.close()
            self.assertEqual(json.loads(p.path.read_text())["status"], "INCOMPLETE")
            self.assertFalse(p.frames)
            self.assertEqual(p.ready, 0)

    def test_cover_one_packet(self):
        with TemporaryDirectory() as tmp:
            p = Packets(Path(tmp), "CAM0")
            for i in range(30):
                p.update(
                    i / 10, frame(), Reading("COVER", "LOCK_AUTO", BOX, RIM, area=50)
                )
            self.assertEqual(p.ready, 1)
            self.assertEqual(json.loads(p.path.read_text())["view"], "partial")

    def test_single_object_not_sustained(self):
        v = Vessel(frame(), RIM)
        a = Actions()
        for i in range(10):
            obj = [((10, 15, 155, 96), 0.9)] if i == 0 else []
            self.assertFalse(a.update([], RIM, i / 10, v.check(frame(), obj, i / 10)))

    def test_hand_mask_blocks_shape(self):
        f = frame()
        v = Vessel(f, RIM)
        f[35:100, 36:150] = 250
        self.assertFalse(v.check(f, [], 1, np.full(f.shape[:2], 255, np.uint8)))

    def test_position(self):
        dark = frame() * 0
        for cups, event in [([], "BLIND"), ([((210, 100, 310, 220), 0.8)], "MOVE")]:
            p = Position(frame(), BOX)
            hits = [p.check(dark, cups, None, i / 5) for i in range(8)]
            self.assertEqual([k for k in hits if k], [event])
            for i in range(8, 14):
                p.check(frame(), [], None, i / 5)
            self.assertFalse(p.status)

    def test_skip_and_occlusion(self):
        m = Monitor()
        m.arm(frame(), Reading("CLEAR", "AUTO", BOX, RIM))
        for i in range(15):
            z, _ = m.step(
                frame().shape, [], [], i / 10, Limits(), frame() * 0, scanned=i == 0
            )
            self.assertEqual(z.state, "CLEAR")
        p = Position(frame(), BOX)
        for i in range(10):
            self.assertFalse(p.check(frame() * 0, [], None, i / 5, True))

    def test_partial_release(self):
        a = Actions()
        for i, (y, gap) in enumerate([(60, 8), (80, 10), (88, 12), (87, 24)]):
            h = np.tile([150, 40], (21, 1))
            h[5, 0], h[17, 0] = 125, 175
            h[4], h[8] = (150 - gap // 2, y), (150 + gap // 2, y)
            events = a.update([h], RIM, i / 10)
        self.assertIn("DROP", events)

    def test_replay_report(self):
        with TemporaryDirectory() as tmp:
            log = Metrics("REPLAY_FILE", 416, Path(tmp))
            z = Reading("UNKNOWN", "LOCK_AUTO", BOX, RIM, actions=("BLIND",))
            p = Packets(log.folder, log.source)
            log.update(z, False, False, 5, frame().shape, Limits())
            p.update(1, frame(), z)
            p.close()
            log.close()
            self.assertEqual(summarize_packets(Path(tmp))[0][-2:], [0, 1])
