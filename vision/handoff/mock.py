"""Offline fixture for the QR backend. Python standard library only."""
import argparse
import json
from pathlib import Path
from time import monotonic, sleep

from ai.events import serve


class Demo:
    def __init__(self, interval):
        self.rows = json.loads(Path(__file__).with_name("snapshots.json").read_text(encoding="utf8"))
        self.start = monotonic()
        self.interval = interval

    def snapshot(self):
        cycle, index = divmod(int((monotonic() - self.start) / self.interval), len(self.rows))
        row = self.rows[index]
        # Rotate session IDs to exercise session boundaries on every loop.
        session = f"sample-session-{cycle + 1}"
        return dict(row, session_id=session if row["session_id"] else None,
                    events=[dict(e, session_id=session) for e in row["events"]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    endpoint = serve(Demo(3), args.port)
    print(f"QR mock only: http://127.0.0.1:{endpoint.server_port}/events", flush=True)
    print("6 stages, 3 seconds each. Press Ctrl+C to stop.", flush=True)
    try:
        while True:
            sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        endpoint.shutdown()
        endpoint.server_close()
