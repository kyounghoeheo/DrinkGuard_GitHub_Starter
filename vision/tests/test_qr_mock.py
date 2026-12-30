from unittest.mock import patch

from vision.handoff.mock import Demo


def test_qr_event_lifecycle():
    with patch("vision.handoff.mock.monotonic", side_effect=[0, 0, 3, 6, 9, 12, 15, 18]):
        demo = Demo(3)
        start, detected, done, second, lost, end, restart = [
            demo.snapshot() for _ in range(7)
        ]

    assert start["session_id"] and not start["events"]
    pending = detected["events"][0]
    assert pending["status"] == "pending" and pending["level"] is None
    result = done["events"][0]
    assert result["event_id"] == pending["event_id"]
    assert result["status"] == "done" and result["level"] == "L2"
    assert result["frame_count"] == len(result["offset_ms"]) == 6
    assert result["offset_ms"] == sorted(result["offset_ms"])

    assert second["events"][1]["status"] == "pending"
    assert lost["view"] == "lost" and lost["events"][0] == result
    failure = lost["events"][1]
    assert failure["event_id"] == second["events"][1]["event_id"]
    assert failure["status"] == "failed" and failure["error"] == "insufficient_frames"
    assert failure["level"] is None and failure["frame_count"] < 6
    assert end["session_id"] is None
    assert all(e["session_id"] == start["session_id"] for e in end["events"])
    assert restart["session_id"] != start["session_id"] and not restart["events"]
