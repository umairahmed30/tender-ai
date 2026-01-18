"""Run the update every morning with a systemd timer of the current user.

If the computer is off at that time, the update runs when you next log in.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from tender_ai.core.config import BACKEND_DIR

NAME = "tender-ai-refresh"
FOLDER = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user"


def escape(value):
    """Protect characters that systemd treats specially inside quotes."""
    return str(value).replace("\\", "\\\\").replace("%", "%%").replace('"', '\\"')


def argument(value):
    """Quote one word of a command. Only commands also expand dollar signs."""
    return '"' + escape(value).replace("$", "$$") + '"'


def units(at):
    """Return the text of the service and of the timer."""
    data = os.getenv("TENDER_DATA_DIR")
    setting = f'Environment="TENDER_DATA_DIR={escape(data)}"\n' if data else ""
    service = (
        "[Unit]\nDescription=Tender AI daily update\n\n[Service]\nType=oneshot\n"
        f"WorkingDirectory={str(BACKEND_DIR).replace('%', '%%')}\n{setting}"
        f"ExecStart={argument(sys.executable)} {argument(BACKEND_DIR / 'tender.py')} refresh\n"
    )
    timer = (
        "[Unit]\nDescription=Run the Tender AI update every day\n\n"
        f"[Timer]\nOnCalendar=*-*-* {at}:00\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n"
    )
    return service, timer


def systemctl(*words):
    subprocess.run(["systemctl", "--user", *words], check=True)


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--at", default="08:00", help="Time on this computer's clock (default: 08:00)")
    parser.add_argument("--off", action="store_true", help="Stop the daily update")
    args = parser.parse_args()
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", args.at):
        parser.error("Write the time as HH:MM, such as 08:00.")
    if not shutil.which("systemctl"):
        parser.exit(1, "This computer has no systemd. Use `tender.py refresh --daily` instead.\n")
    service, timer = FOLDER / f"{NAME}.service", FOLDER / f"{NAME}.timer"
    try:
        if args.off:
            if timer.exists():
                systemctl("disable", "--now", timer.name)
            service.unlink(missing_ok=True)
            timer.unlink(missing_ok=True)
            systemctl("daemon-reload")
            print("The daily update is off.")
            return
        FOLDER.mkdir(parents=True, exist_ok=True)
        for path, text in zip((service, timer), units(args.at), strict=True):
            path.write_text(text, encoding="utf-8")
        systemctl("daemon-reload")
        systemctl("enable", timer.name)
        systemctl("restart", timer.name)
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"systemd did not accept the timer: {exc}\n")
    print(f"The update runs every day at {args.at}. Turn it off with: tender.py schedule --off")
    print(f"See the last run with: journalctl --user -u {NAME} -n 50")
