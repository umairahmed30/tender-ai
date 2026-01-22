"""Run focused offline checks after edits to the daily watch or the MCP surface."""

import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
    event = json.load(sys.stdin)
    target = event.get("tool_input", {}).get("file_path")
    if not target:
        return 0
    file = (root / target).resolve()
    if not file.is_relative_to(root):
        return 0
    path = file.relative_to(root).as_posix()
    checks = []
    if path.startswith(("backend/tender_ai/watch/", "backend/tests/test_watch", "backend/tests/test_daily_watch")) or path in {
        "src/daily_watch.py",
        "evals/replay_watch.py",
        "evals/model_watch.py",
        "evals/watch_cases.json",
        "examples/daily-watch/stateful-run.jsonl",
        "examples/daily-watch/next-run.jsonl",
        "examples/daily-watch/scheduled-run.jsonl",
        "examples/daily-watch/ollama-scheduled-run.jsonl",
    }:
        checks.extend(
            [
                ["-m", "unittest", "discover", "-s", "backend/tests", "-p", "test_*watch*.py"],
                ["evals/replay_watch.py"],
                ["evals/replay_watch.py", "examples/daily-watch/next-run.jsonl"],
                ["evals/replay_watch.py", "examples/daily-watch/scheduled-run.jsonl"],
                ["evals/replay_watch.py", "examples/daily-watch/ollama-scheduled-run.jsonl"],
            ]
        )
    if path in {
        ".mcp.json",
        "backend/tender_mcp.py",
        "backend/tender_ai/watch/ledger.py",
        "requirements-agent.txt",
        "evals/test_deadline_mcp.py",
    }:
        checks.append(["evals/test_deadline_mcp.py"])
    python = root / ".venv/bin/python"
    for args in checks:
        if not python.is_file():
            print("Create .venv and install requirements-agent.txt to run the agent checks.", file=sys.stderr)
            return 2
        result = subprocess.run([python, *args], cwd=root, capture_output=True, text=True)
        if result.returncode:
            print(f"Failed {' '.join(args)}\n{(result.stdout + result.stderr)[-5000:]}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
