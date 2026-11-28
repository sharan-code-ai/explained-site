#!/usr/bin/env bash
# One-time setup on the VM: check GitHub every 5 minutes and publish new commits on main.
# Needs sudo. Safe to run again. Remove with:
#   sudo systemctl disable --now explained-autodeploy.timer
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$(pwd)"
RUN_AS="$(id -un)"

sudo tee /etc/systemd/system/explained-autodeploy.service >/dev/null <<UNIT
[Unit]
Description=Publish new Explained pages from GitHub
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=${RUN_AS}
WorkingDirectory=${REPO}
ExecStart=/bin/bash ${REPO}/tools/autodeploy.sh
Nice=10
TimeoutStartSec=30min
UNIT

sudo tee /etc/systemd/system/explained-autodeploy.timer >/dev/null <<UNIT
[Unit]
Description=Check GitHub for new Explained pages

[Timer]
OnActiveSec=1min
OnBootSec=3min
OnUnitInactiveSec=5min
RandomizedDelaySec=20

[Install]
WantedBy=timers.target
UNIT

sudo systemctl daemon-reload
sudo systemctl enable --now explained-autodeploy.timer
systemctl list-timers explained-autodeploy.timer --no-pager || true
echo "auto-deploy is on: new commits on main go live within about 5 to 10 minutes"
echo "log: journalctl -u explained-autodeploy -n 20 --no-pager"
