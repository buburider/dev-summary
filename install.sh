#!/usr/bin/env bash
# Installs dev-daily-summary: copies scripts to ~/.local/bin, systemd user
# units to ~/.config/systemd/user, writes the workspace-dir config, and
# enables the login + resume-watcher services.
#
# Usage:
#   ./install.sh                # workspace dir defaults to $HOME/ws
#   ./install.sh ~/code/projects # custom workspace dir
set -euo pipefail

WS_DIR="${1:-$HOME/ws}"

BIN_DIR="$HOME/.local/bin"
SYSTEMD_DIR="$HOME/.config/systemd/user"
CONFIG_DIR="$HOME/.config/dev-summary"
DATA_DIR="$HOME/.local/share/dev-summary/reports"
STATE_DIR="$HOME/.local/state/dev-summary"

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$BIN_DIR" "$SYSTEMD_DIR" "$CONFIG_DIR" "$DATA_DIR" "$STATE_DIR"

cp "$SRC_DIR/dev_daily_summary.py" "$BIN_DIR/"
cp "$SRC_DIR/dev_summary_gate.py" "$BIN_DIR/"
cp "$SRC_DIR/dev-summary-watcher.py" "$BIN_DIR/"
chmod +x "$BIN_DIR/dev_daily_summary.py" "$BIN_DIR/dev_summary_gate.py" "$BIN_DIR/dev-summary-watcher.py"

cp "$SRC_DIR/dev-summary-login.service" "$SYSTEMD_DIR/"
cp "$SRC_DIR/dev-summary-resume.service" "$SYSTEMD_DIR/"

cat > "$CONFIG_DIR/dev-summary.env" <<EOF
DEV_SUMMARY_WS_DIR=$WS_DIR
EOF

systemctl --user daemon-reload
systemctl --user enable --now dev-summary-login.service
systemctl --user enable --now dev-summary-resume.service

echo ""
echo "Installed."
echo "  Workspace directory: $WS_DIR"
echo "  Config file:         $CONFIG_DIR/dev-summary.env"
echo "  Reports directory:   $DATA_DIR"
echo ""
echo "To change the workspace directory later: edit the config file above,"
echo "then run: systemctl --user daemon-reload && systemctl --user restart dev-summary-resume.service"
echo ""
echo "Run it manually any time with:"
echo "  $BIN_DIR/dev_daily_summary.py --open"
