import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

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


sys.path.insert(0, str(ROOT / "src"))
from tender_ai import cli  # noqa: E402


class DispatchTests(unittest.TestCase):
    def test_registered_commands_point_to_package_modules(self):
        for name in ("enrich", "ask", "index", "match", "serve", "benchmark-matching", "benchmark-rag"):
            self.assertIn(name, cli.COMMANDS)
        for module_name, entry in cli.COMMANDS.values():
            path = ROOT / "src" / "tender_ai" / (module_name.replace(".", "/") + ".py")
            self.assertTrue(path.is_file(), f"{module_name} is missing at {path}")
            self.assertTrue(entry)

    def test_main_dispatches_through_registry_and_restores_argv(self):
        original = ["tender.py", "match", "--profile", "x.json"]
        with (
            patch.object(cli, "configure_logging"),
            patch.object(cli, "import_module") as import_module,
            patch.object(sys, "argv", original),
        ):
            entry = import_module.return_value.main
            entry.return_value = 7
            self.assertEqual(cli.main(), 7)
            import_module.assert_called_once_with("tender_ai.matching.cli")
            entry.assert_called_once_with()
            self.assertEqual(sys.argv, original)

    def test_help_lists_matching_and_rag_commands(self):
        result = subprocess.run(
            [sys.executable, "src/tender.py", "--help"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        )
        for name in ("enrich", "ask", "index", "match", "serve", "benchmark-matching", "benchmark-rag"):
            self.assertIn(name, result.stdout)
