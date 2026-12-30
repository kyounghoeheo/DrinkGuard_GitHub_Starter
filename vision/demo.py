"""Deterministic input for UI checks, never a model benchmark."""

import cv2
import numpy as np


def sample(seconds, locked=False):
    frame = np.full((540, 960, 3), (39, 32, 22), np.uint8)
    for x in range(0, 960, 40):
        cv2.line(frame, (x, 0), (x, 540), (47, 39, 28))
    for y in range(0, 540, 40):
        cv2.line(frame, (0, y), (960, y), (47, 39, 28))
    phase = seconds % 10
    if locked:
        phase = 0
    if phase >= 9:
        return frame, [], []
    cv2.rectangle(frame, (381, 248), (579, 460), (100, 86, 65), -1)
    cv2.ellipse(frame, (480, 460), (99, 26), 0, 0, 360, (100, 86, 65), -1)
    cv2.ellipse(frame, (480, 249), (99, 30), 0, 0, 360, (161, 150, 130), -1)
    cv2.ellipse(frame, (480, 249), (91, 23), 0, 0, 360, (55, 46, 31), -1)
    x = int(
        np.interp(
            phase, [0, 2, 3, 4, 5, 7, 8, 9], [110, 110, 285, 310, 477, 477, 170, 100]
        )
    )
    points = [(0, 0), (-41, 35), (-62, 67), (-82, 83), (-92, 95)]
    for dx, tip in [(-42, 170), (-10, 185), (23, 175), (54, 151)]:
        points.extend([(dx, 86), (dx, 115), (dx, 135), (dx, tip)])
    hand = np.array(points, np.int32) + np.array((x, 117), np.int32)
    cups = [((380, 219, 580, 486), None)]
    if locked:
        # Three distinct gestures, schematic only. The cup never moves.
        t = seconds % 12
        if t >= 8:
            if 9 < t < 11:
                cv2.rectangle(frame, (199, 74), (465, 217), (204, 206, 210), -1)
                cv2.line(frame, (462, 80), (462, 215), (115, 120, 133), 6)
            return frame, cups, []
        if 4 < t < 8:
            dx = int(np.interp(t, [4, 4.8, 5.8, 6.4, 7.6], [230, 290, 456, 456, 215]))
            gap = int(np.interp(t, [4, 4.6, 6, 6.3, 8], [80, 12, 12, 87, 87]))
            hand[:, 0] += dx - 110
            hand[:, 1] -= 72
            hand[4] = (dx - gap // 2, 240)
            hand[8] = (dx + gap // 2, 240)
            hand[3] = (dx - 33, 200)
            hand[7] = (dx + 24, 194)
        else:
            hand[:, 0] += 306
            hand[:, 1] -= 118
            hand[8] = (
                441,
                int(np.interp(t, [0, 1, 1.6, 2, 3, 4], [166, 166, 252, 252, 166, 166])),
            )
    return frame, cups, [hand]


def illustrated(frame, hands, seconds):
    """Render demo landmarks into the synthetic input, never a camera frame."""
    out = frame.copy()
    t = seconds % 12
    if 9 < t < 11:
        # The local detector uses a rectangle. Give the visual model an
        # actual tilting bottle silhouette in the illustration instead.
        out[70:222, 195:470] = (39, 32, 22)
        angle = float(np.interp(t, [9, 9.6, 10.4, 11], [5, 55, 55, 5]))
        outline = np.int32([[302,116],[393,116],[424,147],[458,147],
                            [458,176],[424,176],[393,207],[302,207]])
        matrix = cv2.getRotationMatrix2D((458,162), -angle, 1)
        matrix[1,2] += 51
        pts = cv2.transform(outline[None], matrix)[0]
        cv2.fillPoly(out, [pts], (189, 184, 100), cv2.LINE_AA)
        cv2.polylines(out, [pts], True, (245,235,195), 3, cv2.LINE_AA)
        cv2.line(out, tuple(pts[3]),tuple(pts[4]),(70,76,58),5)
    for hand in hands:
        for color, width in [((46, 64, 95), 23), ((142, 190, 236), 18)]:
            palm = cv2.convexHull(hand[[0, 1, 5, 9, 13, 17]])
            cv2.fillConvexPoly(out, palm, color, cv2.LINE_AA)
            for start in (17, 13, 9, 5, 1):
                points = hand[start:start+4]
                cv2.polylines(out, [points], False, color, width, cv2.LINE_AA)
                cv2.circle(out, tuple(points[-1]), width//2, color, -1, cv2.LINE_AA)
    return out
