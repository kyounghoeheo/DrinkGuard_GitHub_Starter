"""Exercise v4 -> selected model -> HTTP with synthetic demo inputs only."""
import argparse
from datetime import datetime
from .client import MODELS
from .history import ROOT, JOURNAL, latest

import requests

from vision.demo import illustrated, sample
from vision.packet import Packets
from vision.state import Monitor, Limits
from .events import serve
from .worker import Worker


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS, default="gemma")
    worker = Worker(model=MODELS[parser.parse_args().model])
    server = serve(worker, 0)
    url = f"http://127.0.0.1:{server.server_port}/events"
    try:
        tmp = ROOT / (datetime.now().strftime("%Y%m%d_%H%M%S_%f") + "_check")
        tmp.mkdir(parents=True)
        print("Synthetic check:", tmp)
        monitor = Monitor()
        frame, cups, hands = sample(0, True)
        if not monitor.arm(frame, monitor.step(frame.shape, cups, hands, 0, Limits())[0]):
            raise RuntimeError("Demo setup failed")
        packets = Packets(tmp, "SIMULATED", worker=worker)
        pending = set()
        for i in range(180):
            frame, cups, hands = sample(i / 15, True)
            item, _ = monitor.step(frame.shape, cups, hands, i / 15, Limits(), frame)
            packets.update(i / 15, illustrated(frame, hands, i / 15), item, bool(hands))
            if packets.pending is not None and packets.event_id not in pending:
                row = requests.get(url, timeout=2).json()["events"][-1]
                if row["status"] != "pending" or row["event_id"] != packets.event_id:
                    raise RuntimeError("Missing pending event")
                pending.add(packets.event_id)
        packets.close()
        worker.jobs.join()
        _, _, saved = latest(tmp / JOURNAL)
        rows = requests.get(url, timeout=2).json()["events"]
        for row in rows:
            print(row["local_actions"], row["status"], row["level"],
                  row.get("action"), row.get("evidence_frames"), row.get("latency_ms"),
                  row.get("error", ""), row.get("reason",""), flush=True)
        if saved != rows:
            raise RuntimeError("Saved results do not match local API")
        if not rows or pending != {row["event_id"] for row in rows} or any(
                row["status"] != "done" for row in rows):
            raise SystemExit("Check failed")
        print("PASS: lifecycle and saved results. Synthetic frames do not measure accuracy.")
    finally:
        worker.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()

