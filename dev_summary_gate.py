#!/usr/bin/env python3
"""
dev_summary_gate.py

Decides whether the daily developer summary should run "for the first time
today", where a logical day starts at 07:00 (activity before 07:00 still
counts as part of the previous day). Meant to be called from:
  - a systemd --user oneshot service at login
  - dev-summary-watcher.py right after resuming from suspend

A file lock prevents duplicate runs if both triggers fire close together
(e.g. logging in right as the machine wakes up).
"""

import fcntl
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

CUTOFF_HOUR = 7
STATE_DIR = Path.home() / ".local" / "state" / "dev-summary"
STATE_FILE = STATE_DIR / "last_run"
LOCK_FILE = STATE_DIR / "gate.lock"
MAIN_SCRIPT = Path.home() / ".local" / "bin" / "dev_daily_summary.py"


def logical_date(now: datetime):
    if now.hour < CUTOFF_HOUR:
        return (now - timedelta(days=1)).date()
    return now.date()


def main():
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOCK_FILE.touch(exist_ok=True)

    with open(LOCK_FILE, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)

        now = datetime.now()
        today = logical_date(now)
        last = STATE_FILE.read_text().strip() if STATE_FILE.exists() else ""

        if last == today.isoformat():
            print(f"dev-summary: already ran for logical day {today}, skipping.")
            return

        STATE_FILE.write_text(today.isoformat())
        # lock released automatically when the file handle closes below

    ws_dir = os.environ.get("DEV_SUMMARY_WS_DIR", str(Path.home() / "ws"))
    cmd = [sys.executable, str(MAIN_SCRIPT), "--ws-dir", ws_dir, "--last-24h", "--open"]
    subprocess.run(cmd)


if __name__ == "__main__":
    main()
