# Dev Daily Summary

Scans every git repository under a workspace directory and generates an HTML
report of a day's activity: commits, lines changed, file types touched, and
an estimate of active coding time based on clustering commit timestamps into
work sessions.

It can also trigger itself automatically the first time each day you log in
or resume the machine from suspend — where "day" starts counting at 07:00.

## Files

| File | Purpose |
|---|---|
| `dev_daily_summary.py` | Core script: scans repos, builds the HTML report |
| `dev_summary_gate.py` | Decides if this is the first trigger of the logical day (07:00 cutoff) and runs the summary if so |
| `dev-summary-watcher.py` | Background process listening for the "resume from suspend" DBus signal |
| `dev-summary-login.service` | systemd `--user` unit: runs the gate script at login |
| `dev-summary-resume.service` | systemd `--user` unit: keeps the watcher running |
| `install.sh` | Installs everything and enables the services |

## Requirements

- Python 3.8+
- `git`
- `gdbus` (part of glib2, present on most desktop Linux distros) — needed only for resume detection
- `xdg-open` — used to open the report in your default browser

## Install

```bash
./install.sh                    # workspace dir defaults to $HOME/ws
./install.sh ~/code/projects    # or point it at a custom workspace dir
```

This copies the scripts to `~/.local/bin`, the systemd units to
`~/.config/systemd/user`, writes the workspace directory to
`~/.config/dev-summary/dev-summary.env`, and enables + starts:

- `dev-summary-login.service` — runs once per login session
- `dev-summary-resume.service` — stays running, watches for suspend/resume

The first time you log in, or the first time you resume from suspend after
07:00 on a new day, a browser tab opens with the report automatically.

## Running it manually

You don't need the automatic trigger to use it — run it directly whenever
you want, with any options:

```bash
# Today's summary for the default workspace dir ($DEV_SUMMARY_WS_DIR or $HOME/ws), open in browser
~/.local/bin/dev_daily_summary.py --open

# A specific day
~/.local/bin/dev_daily_summary.py --date 2026-08-14 --open

# A different workspace directory just for this run
~/.local/bin/dev_daily_summary.py --ws-dir ~/other-code --open

# Only count commits from a specific author email (default: each repo's own git config)
~/.local/bin/dev_daily_summary.py --author you@example.com --open

# Treat commits more than 30 minutes apart as separate work sessions (default: 45)
~/.local/bin/dev_daily_summary.py --gap-minutes 30 --open

# Write the report somewhere specific instead of the default reports folder
~/.local/bin/dev_daily_summary.py --output /tmp/summary.html

# Run without touching the trend history file
~/.local/bin/dev_daily_summary.py --no-history
```

Manual runs always regenerate the report and are independent of the
once-per-day automatic trigger — running it by hand never "uses up" or
blocks today's automatic run.

Reports are saved to `~/.local/share/dev-summary/reports/summary-<date>.html`
by default, and a rolling `history.json` in the same parent folder powers the
"last 7 days" trend table in each report.

## Configuration

Edit `~/.config/dev-summary/dev-summary.env`:

```
DEV_SUMMARY_WS_DIR=/home/you/ws
```

After changing it, apply it to the background watcher:

```bash
systemctl --user daemon-reload
systemctl --user restart dev-summary-resume.service
```

(The login trigger picks up the new value automatically on your next login;
manual runs always accept `--ws-dir` too.)

## How "first time today" is decided

`dev_summary_gate.py` tracks the last logical day it ran in
`~/.local/state/dev-summary/last_run`. A logical day starts at 07:00: activity
and triggers between midnight and 06:59 still count as the previous day. Both
the login unit and the resume watcher call this same gate script, and a file
lock prevents a double-run if both fire within moments of each other.

## Checking status / logs

```bash
systemctl --user status dev-summary-login.service
systemctl --user status dev-summary-resume.service
journalctl --user -u dev-summary-resume.service -f
```

## Uninstall

```bash
systemctl --user disable --now dev-summary-login.service dev-summary-resume.service
rm ~/.config/systemd/user/dev-summary-login.service
rm ~/.config/systemd/user/dev-summary-resume.service
rm -rf ~/.local/bin/dev_daily_summary.py ~/.local/bin/dev_summary_gate.py ~/.local/bin/dev-summary-watcher.py
rm -rf ~/.config/dev-summary ~/.local/state/dev-summary
systemctl --user daemon-reload
# optionally, keep or remove your report history:
rm -rf ~/.local/share/dev-summary
```
