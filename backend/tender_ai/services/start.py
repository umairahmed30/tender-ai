"""Start the API and the web app together, and stop both with Ctrl+C."""

import argparse
import shutil
import signal
import subprocess
import sys
import time
import webbrowser

import requests

from tender_ai.core.config import BACKEND_DIR
from tender_ai.services import runs

FRONTEND = BACKEND_DIR.parent / "frontend"
API = "http://127.0.0.1:8000"
WEB = "http://127.0.0.1:3000"
# Files that change the finished web app.
SOURCES = ("app", "components", "lib", "next.config.ts", "package.json", "package-lock.json")


class Problem(Exception):
    """Something the person has to fix, in plain words."""


def answers(address):
    """True when a program listens at this address, whatever it replies."""
    try:
        requests.get(address, timeout=3)
    except requests.Timeout:
        return True
    except requests.RequestException:
        return False
    return True


def newest(*names):
    """Return when the newest of these files or folders was changed."""
    times = [0]
    for name in names:
        path = FRONTEND / name
        files = path.rglob("*") if path.is_dir() else [path]
        times += [file.stat().st_mtime for file in files if file.is_file()]
    return max(times)


def run(command, message):
    print(message, flush=True)
    if subprocess.run(command, cwd=FRONTEND).returncode:
        raise Problem(f"This step failed: {' '.join(command)}")


def prepare(dev=False):
    """Install and build the web app, but only when something changed."""
    npm = shutil.which("npm")
    if not npm or not shutil.which("node"):
        raise Problem("Node.js is missing. Install version 20.9 or newer from https://nodejs.org.")
    installed = newest("node_modules/.package-lock.json")
    if not installed or installed < newest("package-lock.json"):
        run([npm, "install"], "Installing the web app. This is only needed after a change…")
        # npm leaves this file alone when nothing was missing. Its date is our mark.
        (FRONTEND / "node_modules" / ".package-lock.json").touch()
    if not dev and newest(".next/BUILD_ID") < newest(*SOURCES):
        run([npm, "run", "build"], "Building the web app…")


def wait_for(address, process, name, seconds=60):
    """Wait until a server answers. Raises Problem when it stops or takes too long."""
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if process.poll() is not None:
            raise Problem(f"{name} stopped while starting. The reason is printed above.")
        if answers(address):
            return
        time.sleep(0.3)
    raise Problem(f"{name} did not answer after {seconds} seconds.")


def stop(processes):
    """Ask the servers to stop, and force those that do not within ten seconds."""
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def start(dev=False, browser=True):
    """Start both servers, wait until they answer and open the browser."""
    for address, name in ((API, "The Python server"), (WEB, "The web app")):
        if answers(address):
            raise Problem(
                f"{name} is already running, or another program uses {address}. "
                "Stop it with Ctrl+C in its terminal, then try again."
            )
    prepare(dev)
    processes = []
    try:
        # Own process groups: Ctrl+C reaches only this program, which then stops both.
        processes.append(
            subprocess.Popen(
                [sys.executable, str(BACKEND_DIR / "tender.py"), "serve"],
                cwd=BACKEND_DIR,
                start_new_session=True,
            )
        )
        wait_for(API, processes[0], "The Python server")
        mode = "dev" if dev else "start"
        program = FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next"
        processes.append(
            subprocess.Popen(
                [shutil.which("node"), str(program), mode, "-H", "127.0.0.1", "-p", "3000"],
                cwd=FRONTEND,
                start_new_session=True,
            )
        )
        wait_for(WEB, processes[1], "The web app")
        print(f"\nTender AI is ready: {WEB}\nPress Ctrl+C here to stop it.\n", flush=True)
        if browser:
            webbrowser.open(WEB)
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        raise Problem("One of the two servers stopped, so the other was stopped too.")
    finally:
        stop(processes)
        if runs.running():
            print('An update is still running in the background. The page "What\'s new" can stop it.')


def main():
    """Run this command with the options provided in the terminal."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", action="store_true", help="Reload the web app while you change its code")
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    args = parser.parse_args()
    # Closing the terminal or stopping this program from outside also stops both servers.
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, lambda *_: sys.exit(0))
    try:
        start(args.dev, not args.no_browser)
    except KeyboardInterrupt:
        print("\nStopped.")
    except Problem as exc:
        parser.exit(1, f"{exc}\n")
