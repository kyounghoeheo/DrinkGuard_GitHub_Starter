"""Verify the shared synthetic fixtures without network, credentials or third-party modules."""
import json
import unittest
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "shared" / "examples.json"
FIELDS = {"session_id", "event_id", "scenario", "triggers", "view", "level", "message"}
LEVELS = {"L0", "L1", "L2", "UNKNOWN"}


class ExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = json.loads(EXAMPLES.read_text(encoding="utf-8"))

    def test_fields_and_types(self):
        self.assertIsInstance(self.events, list)
        self.assertTrue(self.events)
        for event in self.events:
            with self.subTest(event=event.get("event_id")):
                self.assertEqual(set(event), FIELDS)
                for field in FIELDS - {"triggers"}:
                    self.assertIsInstance(event[field], str)
                    self.assertTrue(event[field].strip())
                self.assertIsInstance(event["triggers"], list)
                self.assertTrue(event["triggers"])
                for trigger in event["triggers"]:
                    self.assertIn(trigger, {"HAND", "OBJECT", "MOVE", "BLIND"})
                self.assertIn(event["view"], {"clear", "partial", "lost"})
                self.assertIn(event["level"], LEVELS)

    def test_unique_events(self):
        ids = {(e["session_id"], e["event_id"]) for e in self.events}
        self.assertEqual(len(ids), len(self.events))

    def test_all_display_states_have_examples(self):
        self.assertEqual({e["level"] for e in self.events}, LEVELS)

    def test_lost_view_is_not_reported_as_normal(self):
        lost = [e for e in self.events if e["view"] == "lost"]
        self.assertTrue(lost)
        for event in lost:
            self.assertEqual(event["level"], "UNKNOWN", event["event_id"])


if __name__ == "__main__":
    unittest.main()
