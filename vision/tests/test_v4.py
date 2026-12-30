import unittest
from unittest.mock import MagicMock

import cv2
import numpy as np

from vision.actions import Actions
from vision.camera import Exposure
from vision.detectors import Detectors
from vision.packet import assess, refine
from vision.position import Position
from vision.state import Limits, Monitor, Reading

BOX = (100, 80, 180, 210)
RIM = (100, 80, 180, 100)


def frame():
    f = np.zeros((240, 360, 3), np.uint8)
    f[80:210, 100:180] = 240
    return f


class Fourth(unittest.TestCase):
    def test_jitter(self):
        m = Monitor()
        f = frame()
        m.step(f.shape, [(BOX, 0.8)], [], 0, Limits(), f)
        z, _ = m.step(f.shape, [((104, 80, 184, 210), 0.9)], [], 0.1, Limits(), f)
        self.assertTrue(100 < z.box[0] < 104)
        self.assertEqual(
            m.step(f.shape, [((210, 80, 290, 210), 0.9)], [], 0.2, Limits(), f)[0].box[
                0
            ],
            210,
        )

    def test_hold_no_lock(self):
        m = Monitor()
        f = frame()
        m.step(f.shape, [(BOX, 0.8)], [], 0, Limits(), f)
        z, _ = m.step(f.shape, [], [], 0.25, Limits(), f)
        self.assertEqual(z.box, BOX)
        self.assertFalse(m.arm(f, z))
        self.assertIsNone(m.step(f.shape, [], [], 0.51, Limits(), f)[0].box)

    def test_disappear_does_not_hold(self):
        f = frame()
        m = Monitor()
        m.step(f.shape, [(BOX, 0.8)], [], 0, Limits(), f)
        self.assertIsNone(m.step(f.shape, [], [], 0.1, Limits(), f * 0)[0].box)

    def test_short_shape_not_pour(self):
        a = Actions()
        for i in range(5):
            self.assertFalse(a.update([], RIM, i * 0.1, "SHAPE"))
        self.assertIn("POUR", a.update([], RIM, 0.6, "SHAPE"))

    def test_reacquire_pinch(self):
        a = Actions()
        for i, y in enumerate([46, 53, 64, 82]):
            h = np.tile([140, 25], (21, 1))
            h[5, 0], h[17, 0] = 115, 165
            h[4], h[8] = (136, y), (144, y)
            a.update([h], RIM, i / 10)
        a.update([], RIM, 0.5)
        h[4, 0], h[8, 0] = 118, 162
        self.assertIn("DROP", a.update([h], RIM, 0.7))

    def test_quality(self):
        q = assess([frame() * 0] * 6)
        self.assertEqual(q["near_duplicates"], 5)
        self.assertEqual(set(q["flags"]), {"DARK", "SIMILAR", "SOFT"})

    def test_refine(self):
        f = frame()
        shots = [(i / 10, f) for i in range(6)]
        out = refine(shots, shots + [(0.25, f * 0)], 0.2)
        self.assertEqual([t for t, _ in out], [0, 0.1, 0.2, 0.25, 0.4, 0.5])

    def test_dshow_restore(self):
        c = MagicMock()
        c.getBackendName.return_value = "DSHOW"
        state = {cv2.CAP_PROP_AUTO_EXPOSURE: 1, cv2.CAP_PROP_EXPOSURE: -3}
        c.get.side_effect = state.get
        c.set.side_effect = lambda k, v: state.update({k: v}) or True
        x = Exposure(c)
        x.limit()
        self.assertEqual(state[cv2.CAP_PROP_EXPOSURE], -5)
        x.restore()
        self.assertEqual(state[cv2.CAP_PROP_AUTO_EXPOSURE], 1)
        self.assertEqual(state[cv2.CAP_PROP_EXPOSURE], -3)

    def test_unsupported(self):
        c = MagicMock()
        c.getBackendName.return_value = "MSMF"
        Exposure(c).limit()
        c.set.assert_not_called()

    def test_anchor(self):
        d = Detectors.__new__(Detectors)
        d.anchor = None
        weak = [(BOX, 0.2)]
        self.assertFalse(d.continue_cup(weak, 0))
        d.continue_cup([(BOX, 0.7)], 0.2)
        self.assertEqual(d.continue_cup(weak, 0.4), weak)
        self.assertFalse(d.continue_cup([((190, 80, 270, 210), 0.25)], 0.5))
        self.assertFalse(d.continue_cup(weak, 0.71))
        self.assertFalse(
            Monitor().arm(frame(), Reading("CLEAR", "AUTO", BOX, RIM, 0.2))
        )

    def test_shift_of_clipped_cup(self):
        p = Position(frame(), BOX)
        shifted = [((100, 10, 180, 210), 0.9)]
        self.assertEqual(
            [p.check(frame(), shifted, None, t) for t in (0, 0.2, 0.4)],
            ["", "", "MOVE"],
        )

    def test_motion_sequence(self):
        f = frame()
        m = Monitor()
        m.arm(f, Reading("CLEAR", "MANUAL", BOX, RIM))
        signals = []
        for i in range(15):
            cups = [((215, 80, 295, 210), 0.9)] if i < 5 else []
            z, _ = m.step(f.shape, cups, [], i * 0.2, Limits(), f * 0 if i < 10 else f)
            signals.extend(z.actions)
        self.assertEqual(signals, ["MOVE", "BLIND"])
        self.assertEqual(z.state, "CLEAR")
