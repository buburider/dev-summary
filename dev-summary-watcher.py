#!/usr/bin/env python3
"""
dev-summary-watcher.py

Long-running process (managed by systemd --user) that listens for the
"resume from suspend" DBus signal on org.freedesktop.login1
(PrepareForSleep with argument "false" means the machine just woke up) and
calls dev_summary_gate.py, which decides whether this is the first trigger
of the logical day.

Uses `gdbus monitor`, the same dbus-based approach already used for the
GNOME screen-unlock notification.
"""

import subprocess
import sys
from pathlib import Path

GATE_SCRIPT = Path.home() / ".local" / "bin" / "dev_summary_gate.py"


def main():
    cmd = ["gdbus", "monitor", "--system", "--dest", "org.freedesktop.login1"]
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, bufsize=1)
    except FileNotFoundError:
        print("error: gdbus not found; install glib2/gdbus tools.", file=sys.stderr)
        sys.exit(1)

    for line in proc.stdout:
        if "PrepareForSleep" in line and "false" in line:
            subprocess.run([sys.executable, str(GATE_SCRIPT)])


if __name__ == "__main__":
    main()
