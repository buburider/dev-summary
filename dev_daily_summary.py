#!/usr/bin/env python3
"""
dev_daily_summary.py

Scans every git repository under a workspace directory and generates an HTML
report summarizing a developer's activity for a given day: commits, lines
changed, languages touched, and an estimated amount of active coding time
based on clustering commit timestamps into work sessions.

Typical usage:
    ./dev_daily_summary.py                       # today, $HOME/ws, opens nothing
    ./dev_daily_summary.py --open                 # today, open report in browser
    ./dev_daily_summary.py --date 2026-08-14       # a specific day
    ./dev_daily_summary.py --last-24h             # last 24 hours rolling window
    ./dev_daily_summary.py --ws-dir ~/code --open  # custom workspace dir
"""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, time as dtime
from pathlib import Path

DEFAULT_DATA_DIR = Path.home() / ".local" / "share" / "dev-summary"
DEFAULT_HISTORY_FILE = DEFAULT_DATA_DIR / "history.json"
DEFAULT_REPORTS_DIR = DEFAULT_DATA_DIR / "reports"

SKIP_DIR_NAMES = {
    ".git", "node_modules", "venv", ".venv", "__pycache__",
    "dist", "build", ".tox", ".mypy_cache", ".pytest_cache", "target",
}

SESSION_GAP_DEFAULT_MINUTES = 45
SESSION_HEAD_BUFFER_MINUTES = 15    # assumed setup/thinking time before a session's first commit
SESSION_SINGLE_COMMIT_MINUTES = 20  # assumed duration for an isolated single-commit session


def find_git_repos(ws_dir: Path):
    import os

    repos = []
    for root, dirs, _files in os.walk(ws_dir):
        if ".git" in dirs:
            repos.append(Path(root))
        dirs[:] = [d for d in dirs if d not in SKIP_DIR_NAMES]
    return repos


def git_author_identity(repo: Path):
    try:
        email = subprocess.run(
            ["git", "-C", str(repo), "config", "user.email"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        return email or None
    except subprocess.CalledProcessError:
        return None


def collect_commits(repo: Path, author: str, day_start: datetime, day_end: datetime):
    """Return a list of {hash, date, subject, files: [(added, removed, path), ...]}."""
    cmd = [
        "git", "-C", str(repo), "log", "--all",
        f"--author={author}",
        f"--since={day_start.isoformat()}",
        f"--until={day_end.isoformat()}",
        "--date=iso-strict",
        "--pretty=format:COMMIT|%H|%ad|%s",
        "--numstat",
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    except subprocess.CalledProcessError:
        return []

    commits = []
    current = None
    for line in result.stdout.splitlines():
        if line.startswith("COMMIT|"):
            if current is not None:
                commits.append(current)
            _, chash, cdate, subject = line.split("|", 3)
            current = {"hash": chash, "date": datetime.fromisoformat(cdate), "subject": subject, "files": []}
        elif line.strip() and current is not None:
            parts = line.split("\t")
            if len(parts) == 3:
                added, removed, path = parts
                added = 0 if added == "-" else int(added)
                removed = 0 if removed == "-" else int(removed)
                current["files"].append((added, removed, path))
    if current is not None:
        commits.append(current)
    return commits


def extension_of(path: str) -> str:
    name = Path(path).name
    if "." not in name:
        return "(no ext)"
    return "." + name.rsplit(".", 1)[-1]


def build_sessions(all_commit_times, gap_minutes: int):
    """Cluster sorted commit datetimes into work sessions and estimate their duration."""
    if not all_commit_times:
        return []
    times = sorted(all_commit_times)
    clusters = []
    cluster = [times[0]]
    for t in times[1:]:
        if (t - cluster[-1]) <= timedelta(minutes=gap_minutes):
            cluster.append(t)
        else:
            clusters.append(cluster)
            cluster = [t]
    clusters.append(cluster)

    sessions = []
    for c in clusters:
        start, end = c[0], c[-1]
        if len(c) == 1:
            duration = timedelta(minutes=SESSION_SINGLE_COMMIT_MINUTES)
            start_est = start - timedelta(minutes=SESSION_SINGLE_COMMIT_MINUTES)
        else:
            duration = (end - start) + timedelta(minutes=SESSION_HEAD_BUFFER_MINUTES)
            start_est = start - timedelta(minutes=SESSION_HEAD_BUFFER_MINUTES)
        sessions.append({
            "start": start_est,
            "end": end,
            "duration_minutes": int(duration.total_seconds() // 60),
            "commit_count": len(c),
        })
    return sessions


def analyze(ws_dir: Path, start: datetime, end: datetime, author_filter, gap_minutes, date_label: str):

    repos = find_git_repos(ws_dir)
    per_repo = {}
    per_ext = defaultdict(lambda: {"added": 0, "removed": 0, "files": 0})
    all_commit_times = []
    total_commits = total_added = total_removed = 0

    for repo in repos:
        author = author_filter or git_author_identity(repo)
        if not author:
            continue
        commits = collect_commits(repo, author, start, end)
        if not commits:
            continue

        repo_added = repo_removed = 0
        for c in commits:
            all_commit_times.append(c["date"])
            for added, removed, path in c["files"]:
                repo_added += added
                repo_removed += removed
                ext = extension_of(path)
                per_ext[ext]["added"] += added
                per_ext[ext]["removed"] += removed
                per_ext[ext]["files"] += 1

        per_repo[repo.name] = {
            "path": str(repo),
            "commits": len(commits),
            "added": repo_added,
            "removed": repo_removed,
            "subjects": [c["subject"] for c in commits],
        }
        total_commits += len(commits)
        total_added += repo_added
        total_removed += repo_removed

    sessions = build_sessions(all_commit_times, gap_minutes)
    active_minutes = sum(s["duration_minutes"] for s in sessions)

    return {
        "date": date_label,
        "ws_dir": str(ws_dir),
        "repos_scanned": len(repos),
        "repos_touched": len(per_repo),
        "total_commits": total_commits,
        "total_added": total_added,
        "total_removed": total_removed,
        "active_minutes": active_minutes,
        "sessions": sessions,
        "per_repo": per_repo,
        "per_ext": dict(per_ext),
    }


def format_minutes(m: int) -> str:
    h, mm = divmod(m, 60)
    return f"{h}h {mm:02d}m" if h else f"{mm}m"


def escape(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def load_history(history_file: Path):
    if history_file.exists():
        try:
            return json.loads(history_file.read_text())
        except json.JSONDecodeError:
            return []
    return []


def save_history(history_file: Path, data: dict):
    history = load_history(history_file)
    history = [h for h in history if h["date"] != data["date"]]
    history.append({
        "date": data["date"],
        "commits": data["total_commits"],
        "active_minutes": data["active_minutes"],
        "repos_touched": data["repos_touched"],
        "added": data["total_added"],
        "removed": data["total_removed"],
    })
    history.sort(key=lambda h: h["date"])
    history_file.parent.mkdir(parents=True, exist_ok=True)
    history_file.write_text(json.dumps(history, indent=2))
    return history


HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Dev daily summary - {date}</title>
<style>
  :root {{
    --bg: #0f1115; --panel: #171a21; --border: #262a35;
    --text: #e6e8ee; --muted: #8b90a0;
    --accent: #5b8cff; --add: #4caf7d; --rem: #e05a5a;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 32px 24px 64px;
    background: var(--bg); color: var(--text);
    font-family: -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  }}
  .wrap {{ max-width: 920px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; }}
  .subtitle {{ color: var(--muted); font-size: 13px; margin-bottom: 28px; }}
  .cards {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 32px; }}
  .card {{
    background: var(--panel); border: 1px solid var(--border);
    border-radius: 10px; padding: 16px;
  }}
  .card .value {{ font-size: 24px; font-weight: 600; }}
  .card .label {{ font-size: 12px; color: var(--muted); margin-top: 2px; }}
  section {{ margin-bottom: 32px; }}
  h2 {{ font-size: 15px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; background: var(--panel); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }}
  th, td {{ text-align: left; padding: 10px 14px; font-size: 13px; border-bottom: 1px solid var(--border); }}
  th {{ color: var(--muted); font-weight: 500; font-size: 12px; }}
  tr:last-child td {{ border-bottom: none; }}
  .add {{ color: var(--add); }}
  .rem {{ color: var(--rem); }}
  .bar {{ height: 8px; background: var(--accent); border-radius: 4px; }}
  .bar.hist {{ background: #7a5bff; }}
  tr.today td {{ font-weight: 600; }}
  footer {{ color: var(--muted); font-size: 12px; margin-top: 40px; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>Dev daily summary</h1>
  <div class="subtitle">{date} &middot; scanned {ws_dir}</div>

  <div class="cards">
    <div class="card"><div class="value">{total_commits}</div><div class="label">Commits</div></div>
    <div class="card"><div class="value">{active_time}</div><div class="label">Estimated active time</div></div>
    <div class="card"><div class="value">{repos_touched} / {repos_scanned}</div><div class="label">Repos touched / scanned</div></div>
    <div class="card"><div class="value">+{total_added} / -{total_removed}</div><div class="label">Lines changed</div></div>
  </div>

  <section>
    <h2>Work sessions ({session_count})</h2>
    <table>
      <tr><th>Time range</th><th>Duration</th><th>Commits</th></tr>
      {session_rows}
    </table>
  </section>

  <section>
    <h2>By repository</h2>
    <table>
      <tr><th>Repo</th><th>Commits</th><th>Added</th><th>Removed</th><th>Share</th></tr>
      {repo_rows}
    </table>
  </section>

  <section>
    <h2>By file type</h2>
    <table>
      <tr><th>Extension</th><th>Files touched</th><th>Added</th><th>Removed</th></tr>
      {ext_rows}
    </table>
  </section>

  <section>
    <h2>Last 7 days</h2>
    <table>
      <tr><th>Date</th><th>Commits</th><th>Active time</th><th>vs. max in range</th></tr>
      {history_rows}
    </table>
  </section>

  <footer>Generated by dev_daily_summary.py &middot; session gap threshold configurable with --gap-minutes</footer>
</div>
</body>
</html>
"""


def render_html(data: dict, history: list) -> str:
    repo_rows = ""
    max_commits = max((r["commits"] for r in data["per_repo"].values()), default=1) or 1
    for name, r in sorted(data["per_repo"].items(), key=lambda kv: -kv[1]["commits"]):
        width = int(100 * r["commits"] / max_commits)
        repo_rows += (
            f"<tr><td>{escape(name)}</td><td>{r['commits']}</td>"
            f"<td class=\"add\">+{r['added']}</td><td class=\"rem\">-{r['removed']}</td>"
            f"<td><div class=\"bar\" style=\"width:{width}%\"></div></td></tr>"
        )

    ext_rows = ""
    for ext, s in sorted(data["per_ext"].items(), key=lambda kv: -(kv[1]["added"] + kv[1]["removed"])):
        ext_rows += (
            f"<tr><td>{escape(ext)}</td><td>{s['files']}</td>"
            f"<td class=\"add\">+{s['added']}</td><td class=\"rem\">-{s['removed']}</td></tr>"
        )

    session_rows = ""
    for s in data["sessions"]:
        session_rows += (
            f"<tr><td>{s['start'].strftime('%H:%M')} - {s['end'].strftime('%H:%M')}</td>"
            f"<td>{format_minutes(s['duration_minutes'])}</td><td>{s['commit_count']}</td></tr>"
        )

    history_tail = history[-7:]
    max_active = max((h["active_minutes"] for h in history_tail), default=1) or 1
    history_rows = ""
    for h in history_tail:
        width = int(100 * h["active_minutes"] / max_active)
        cls = " class=\"today\"" if h["date"] == data["date"] else ""
        history_rows += (
            f"<tr{cls}><td>{h['date']}</td><td>{h['commits']}</td>"
            f"<td>{format_minutes(h['active_minutes'])}</td>"
            f"<td><div class=\"bar hist\" style=\"width:{width}%\"></div></td></tr>"
        )

    return HTML_TEMPLATE.format(
        date=data["date"],
        ws_dir=escape(data["ws_dir"]),
        repos_scanned=data["repos_scanned"],
        repos_touched=data["repos_touched"],
        total_commits=data["total_commits"],
        total_added=data["total_added"],
        total_removed=data["total_removed"],
        active_time=format_minutes(data["active_minutes"]),
        session_count=len(data["sessions"]),
        repo_rows=repo_rows or "<tr><td colspan=5>No activity</td></tr>",
        ext_rows=ext_rows or "<tr><td colspan=4>No activity</td></tr>",
        session_rows=session_rows or "<tr><td colspan=3>No sessions</td></tr>",
        history_rows=history_rows or "<tr><td colspan=4>No history yet</td></tr>",
    )


def main():
    import os

    parser = argparse.ArgumentParser(description="Generate a daily developer activity summary.")
    parser.add_argument(
        "--ws-dir",
        default=os.environ.get("DEV_SUMMARY_WS_DIR", str(Path.home() / "ws")),
        help="Workspace directory to scan for git repos (default: $DEV_SUMMARY_WS_DIR or $HOME/ws)",
    )

    date_group = parser.add_mutually_exclusive_group()
    date_group.add_argument("--date", default=None, help="Target date YYYY-MM-DD (default: today)")
    date_group.add_argument("--last-24h", action="store_true", help="Show last 24 hours instead of a single day")

    parser.add_argument("--author", default=None, help="Filter by git author email (default: each repo's configured user.email)")
    parser.add_argument("--gap-minutes", type=int, default=SESSION_GAP_DEFAULT_MINUTES, help="Max gap between commits counted as the same work session")
    parser.add_argument("--output", default=None, help="Output HTML path (default: ~/.local/share/dev-summary/reports/summary-<date>.html)")
    parser.add_argument("--history-file", default=str(DEFAULT_HISTORY_FILE), help="Path to the JSON history file")
    parser.add_argument("--no-history", action="store_true", help="Do not read or update the history file")
    parser.add_argument("--open", action="store_true", help="Open the generated report in the default browser")
    args = parser.parse_args()

    ws_dir = Path(args.ws_dir).expanduser()
    if not ws_dir.is_dir():
        print(f"error: workspace directory not found: {ws_dir}", file=sys.stderr)
        sys.exit(1)

    now = datetime.now()
    if args.last_24h:
        start = now - timedelta(hours=24)
        end = now
        date_label = f"{start.strftime('%Y-%m-%d %H:%M')} → {end.strftime('%Y-%m-%d %H:%M')}"
    else:
        target_date = datetime.strptime(args.date, "%Y-%m-%d").date() if args.date else now.date()
        start = datetime.combine(target_date, dtime.min)
        end = start + timedelta(days=1)
        date_label = target_date.isoformat()

    data = analyze(ws_dir, start, end, args.author, args.gap_minutes, date_label)

    history = []
    if not args.no_history:
        history = save_history(Path(args.history_file).expanduser(), data)

    output_path = (
        Path(args.output).expanduser() if args.output
        else DEFAULT_REPORTS_DIR / f"summary-{now.strftime('%Y%m%d-%H%M')}.html"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_html(data, history))

    print(f"Repos scanned: {data['repos_scanned']}  |  touched: {data['repos_touched']}")
    print(f"Commits: {data['total_commits']}  (+{data['total_added']} / -{data['total_removed']})")
    print(f"Estimated active time: {format_minutes(data['active_minutes'])} across {len(data['sessions'])} session(s)")
    print(f"Report written to: {output_path}")

    if args.open:
        import time

        def _browser_running():
            try:
                r = subprocess.run(
                    ["pgrep", "-x", "firefox|chromium|chrome"],
                    capture_output=True, timeout=3,
                )
                return r.returncode == 0
            except FileNotFoundError:
                return False

        if not _browser_running():
            print("Waiting for browser to start...")
            for _ in range(20):
                time.sleep(1)
                if _browser_running():
                    break

        try:
            subprocess.Popen(["xdg-open", str(output_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            print("warning: xdg-open not found; open the report manually.", file=sys.stderr)


if __name__ == "__main__":
    main()
