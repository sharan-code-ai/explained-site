#!/usr/bin/env bash
# Publish new commits from GitHub by itself. A systemd timer runs this every few minutes.
# It only calls deploy.sh when origin/main has moved past the last commit that deployed cleanly.
set -euo pipefail
cd "$(dirname "$0")/.."

MARK="$HOME/.explained-last-deployed"
exec 9>/tmp/explained-deploy.lock
flock -n 9 || { echo "another deploy is running, skipping"; exit 0; }

timeout 90 git fetch --quiet origin main
NEW="$(git rev-parse origin/main)"
OLD="$(cat "$MARK" 2>/dev/null || true)"

if [ "$NEW" = "$OLD" ]; then
  echo "up to date at ${NEW:0:7}"
  exit 0
fi

echo "new commit ${NEW:0:7} on main (last deployed: ${OLD:0:7}), deploying"
bash tools/deploy.sh
echo "$NEW" > "$MARK"
echo "done: ${NEW:0:7} is live"
