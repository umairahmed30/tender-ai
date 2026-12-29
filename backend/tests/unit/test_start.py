"""Test starting the API and the web app with one command."""

import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tender_ai.services import start


class StartTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        patcher = patch.object(start, "FRONTEND", self.folder)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, age):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
        os.utime(path, (1_000_000 - age, 1_000_000 - age))

    def steps(self, dev=False):
        with patch.object(start, "run") as run, patch.object(start.shutil, "which", return_value="/bin/npm"):
            start.prepare(dev)
        return [call.args[0][1:] for call in run.call_args_list]

    def test_install_and_build_only_after_a_change(self):
        (self.folder / "node_modules").mkdir()
        self.write("package-lock.json", 50)
        self.write("app/page.tsx", 40)
        self.assertEqual(self.steps(), [["install"], ["run", "build"]])
        self.assertEqual(self.steps(), [["run", "build"]])
        self.write("node_modules/.package-lock.json", 30)
        self.write(".next/BUILD_ID", 20)
        self.assertEqual(self.steps(), [])
        self.write("app/page.tsx", 10)
        self.assertEqual(self.steps(), [["run", "build"]])
        self.assertEqual(self.steps(dev=True), [])
        self.write("package-lock.json", 5)
        self.assertEqual(self.steps(dev=True), [["install"]])

    def test_problems_are_explained(self):
        with patch.object(start.shutil, "which", return_value=None):
            with self.assertRaisesRegex(start.Problem, "Node.js is missing"):
                start.prepare()
        with patch.object(start, "answers", return_value=True):
            with self.assertRaisesRegex(start.Problem, "already running"):
                start.start()

    def test_a_server_that_stops_ends_the_start(self):
        process = subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"])
        process.wait()
        with patch.object(start, "answers", return_value=False):
            with self.assertRaisesRegex(start.Problem, "stopped while starting"):
                start.wait_for("http://127.0.0.1:1", process, "The Python server")

    def test_stop_ends_running_programs(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        start.stop([process])
        self.assertIsNotNone(process.poll())


if __name__ == "__main__":
    unittest.main()
