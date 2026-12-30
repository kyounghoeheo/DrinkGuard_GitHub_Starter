"""xyxy boxes and pixel-space proxies. These are not physical measurements."""

import cv2
import numpy as np

PALM = [0, 1, 5, 9, 13, 17]
FINGERS = [(0, 1, 2, 3, 4)] + [tuple(range(i, i + 4)) for i in (5, 9, 13, 17)]


def relative(box, rim):
    x, y, r, b = box
    return tuple((v - o) / d for v, o, d in zip(rim, (x, y, x, y), (r - x, b - y) * 2))


def rim_box(box, offsets=None):
    x, y, r, b = box
    if offsets is None:
        return x, y, r, min(b, y + max(6, round((b - y) * 0.23)))
    return tuple(
        round(o + v * d) for v, o, d in zip(offsets, (x, y, x, y), (r - x, b - y) * 2)
    )


def ellipse(box):
    x, y, r, b = box
    return ((x + r) // 2, (y + b) // 2), (max(1, (r - x) // 2), max(1, (b - y) // 2))


def hand_mask(shape, hands):
    mask = np.zeros(shape[:2], np.uint8)
    for hand in hands:
        cv2.fillConvexPoly(mask, cv2.convexHull(hand[PALM]), 255)
        thickness = max(3, round(0.17 * np.linalg.norm(hand[5] - hand[17])))
        for finger in FINGERS:
            cv2.polylines(mask, [hand[list(finger)]], False, 255, thickness)
    return mask


def measure(box, mask):
    # Only the visible part of the ellipse counts. No hand gives an undefined gap.
    center, axes = ellipse(box)
    rim = np.zeros_like(mask)
    cv2.ellipse(rim, center, axes, 0, 0, 360, 255, -1)
    total = cv2.countNonZero(rim)
    common = cv2.bitwise_and(mask, rim)
    n = cv2.countNonZero(common)
    if not total or not cv2.countNonZero(mask):
        return None, 0.0, common
    if n:
        return 0.0, 100 * n / total, common
    gap = cv2.distanceTransform(cv2.bitwise_not(mask), cv2.DIST_L2, 3)
    return cv2.minMaxLoc(gap, mask=rim)[0] / (2 * axes[0]), 0.0, common


def overlay(frame, hands, box, rim, common, color):
    out = frame.copy()
    if box:
        cv2.rectangle(out, box[:2], box[2:], (185, 213, 89), 2)
    if common is not None:
        out[common > 0] = color
    if rim:
        cv2.ellipse(out, *ellipse(rim), 0, 0, 360, color, 3, cv2.LINE_AA)
    for hand in hands:
        for chain in FINGERS + [PALM]:
            cv2.polylines(
                out, [hand[list(chain)]], chain == PALM, (255, 178, 86), 2, cv2.LINE_AA
            )
        for p in hand:
            cv2.circle(out, tuple(p), 3, (242, 250, 255), -1, cv2.LINE_AA)
    return out
