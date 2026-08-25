# AGENTS.md

## What this is

A Python CLI tool that scans git repos under a workspace dir and generates an HTML daily activity report. Includes systemd integration for automatic triggers at login and resume-from-suspend.

## Key files

- `dev_daily_summary.py` — core script (scans repos, builds HTML report)
- `dev_summary_gate.py` — once-per-day gate (07:00 logical day cutoff, file lock prevents double-run)
- `dev-summary-watcher.py` — listens for DBus resume-from-suspend signal
- `install.sh` — copies scripts to `~/.local/bin`, systemd units to `~/.config/systemd/user`, enables services

## Manual run

```bash
python3 dev_daily_summary.py --open                    # today, open in browser
python3 dev_daily_summary.py --date 2026-08-14 --open  # specific day
python3 dev_daily_summary.py --last-24h --open         # rolling 24h window
```

No test suite, linter, or formatter exists. Verify changes by running the script and confirming it produces valid HTML output.

## Runtime deps

- Python 3.8+, `git` CLI, `gdbus` (for suspend detection), `xdg-open` (for `--open`)

## Gotchas

- Logical day starts at 07:00; activity 00:00–06:59 counts as previous day (`dev_summary_gate.py:29`)
- Scripts install to `~/.local/bin` and reference hardcoded paths there — not runnable from source without adjusting `MAIN_SCRIPT` / `GATE_SCRIPT` constants
- The login service runs `find -mtime +7 -delete` on reports after generating one (auto-cleanup)
- Reports go to `~/.local/share/dev-summary/reports/`, history to `history.json` in the same parent dir
- Config: `~/.config/dev-summary/dev-summary.env` sets `DEV_SUMMARY_WS_DIR`
- `.env` files are gitignored
- After editing scripts, copy to `~/.local/bin/` (that's what systemd runs, not the source tree)
- At login, the gate fires before the browser has started — `xdg-open` silently fails. The script now waits for a browser process before calling it.
