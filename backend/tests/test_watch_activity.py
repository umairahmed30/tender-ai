import json
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tender_ai.watch.activity import summarize


class ActivityTests(unittest.TestCase):
    def test_calendar_days_and_interrupted_attempts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for stamp, outcome in [
                ("20270103T010000000000Z", "verify_submission_time"),
                ("20270103T110000000000Z", "unchanged"),
                ("20270102T010000000000Z", "failed"),
                ("20270102T130000000000Z", "truncated"),
                ("20261201T010000000000Z", "unchanged"),
            ]:
                folder = root / stamp
                folder.mkdir()
                start = json.dumps({"backend": "test"})
                end = json.dumps({"outcome": outcome}) if outcome != "truncated" else "{"
                (folder / "trace.jsonl").write_text(start + "\n" + end)
                if outcome not in ("failed", "truncated"):
                    (folder / "result.json").write_text(end)
            result = summarize(root, 2, date(2027, 1, 3))
            self.assertEqual(result["days_with_completed_runs"], 1)
            self.assertEqual(result["attempts_by_backend"], {"test": 4})
            self.assertEqual(result["outcomes_by_day"]["2027-01-02"], {"failed": 1, "incomplete": 1})
