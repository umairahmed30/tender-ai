import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


class CommandTests(unittest.TestCase):
    def test_both_launchers_extract_the_same_sample(self):
        with TemporaryDirectory() as folder:
            reports = []
            for command in (["src/tender.py", "extract"], ["src/extract.py"]):
                output = Path(folder) / (command[0].split("/")[-1] + ".json")
                subprocess.run(
                    [sys.executable, *command, "examples/ai_demo.txt", "--no-ai", "--output", output],
                    cwd=ROOT,
                    check=True,
                    capture_output=True,
                )
                reports.append(json.loads(output.read_text()))
                self.assertTrue(output.with_suffix(".checklist.md").is_file())
            self.assertEqual(reports[0]["fields"]["cpv"][0]["value"], "79620000-6")
            self.assertEqual(*reports)
