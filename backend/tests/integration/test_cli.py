import json
import subprocess
import sys
import unittest
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tender_ai import cli

BACKEND = Path(__file__).resolve().parents[2]


def tender(*arguments):
    command = [sys.executable, "tender.py", *map(str, arguments)]
    return subprocess.run(command, cwd=BACKEND, check=True, capture_output=True, text=True).stdout


class CommandTests(unittest.TestCase):
    def test_extract_reads_the_sample(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "report.json"
            tender("extract", "tests/files/demo.txt", "--no-ai", "--output", output)
            report = json.loads(output.read_text())
            self.assertEqual(report["fields"]["cpv"][0]["value"], "79620000-6")
            self.assertTrue(output.with_suffix(".checklist.md").is_file())

    def test_help_lists_every_command(self):
        text = tender("--help")
        for name in cli.COMMANDS:
            self.assertIn(name, text)

    def test_every_command_exists(self):
        for name, (module, function) in cli.COMMANDS.items():
            with self.subTest(command=name):
                self.assertTrue(callable(getattr(import_module(f"tender_ai.{module}"), function)))

    def test_arguments_reach_the_command(self):
        original = ["tender.py", "match", "--profile", "x.json"]
        with (
            patch.object(cli, "configure_logging"),
            patch.object(cli, "load_settings"),
            patch.object(cli, "import_module") as import_command,
            patch.object(sys, "argv", original),
        ):
            import_command.return_value.main.return_value = 7
            self.assertEqual(cli.main(), 7)
            import_command.assert_called_once_with("tender_ai.matching.cli")
            self.assertEqual(sys.argv, original)


if __name__ == "__main__":
    unittest.main()
