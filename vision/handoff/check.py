"""Run offline against real packet assembly, with synthetic frames only."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from vision.demo import sample
from vision.packet import Packets, validate_local
from vision.state import Reading


def run():
    cases = json.loads(
        Path(__file__).with_name("cases.json").read_text(encoding="utf-8-sig")
    )
    delivered = set()
    with TemporaryDirectory() as tmp:
        for case in cases:
            received = []

            def inspect(wire, received=received):
                validate_local(wire)
                obj = json.loads(wire)
                if obj["source"] != "SIMULATED" or len(obj["images"]) != 6:
                    raise ValueError("Unexpected packet")
                received.append(obj["event_id"])

            p = Packets(Path(tmp), "SIMULATED", sink=inspect)
            for i in range(case["samples"]):
                frame, cups, _ = sample(i / 10, True)
                cue = case["cue"] if i == 5 else None
                item = Reading("CLEAR", "LOCK_MANUAL", cups[0][0], (380, 219, 580, 280))
                if cue:
                    if cue == "COVER":
                        item.state = "COVER"
                    else:
                        item.actions = (cue,)
                    if cue in ("TIP", "COVER", "DROP"):
                        item.area = 25
                    if cue in ("MOVE", "BLIND"):
                        item.state = "UNKNOWN"
                p.update(i / 10, frame, item)
            p.close()
            header = json.loads(p.path.read_text(encoding="utf8").splitlines()[-1])
            for field in ("status", "actions", "triggers", "view", "frame_count"):
                if header[field] != case["header"][field]:
                    raise ValueError((case["id"], field, header[field]))
            if "images" in header or "level" in header or "message" in header:
                raise ValueError("Unexpected stored data")
            expected = [header["event_id"]] if header["status"] == "READY" else []
            if received != expected or delivered.intersection(received):
                raise ValueError("Unexpected delivery")
            delivered.update(received)
            print(case["id"], header["status"], header["frame_count"], header["view"])
    print("OFFLINE OK", len(cases), "cases", len(delivered), "six-frame packets")


if __name__ == "__main__":
    run()
