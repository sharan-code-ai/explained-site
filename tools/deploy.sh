#!/usr/bin/env bash
# Run on the VM:  bash ~/explained-site/tools/deploy.sh
# Pulls the latest pages from GitHub, rebuilds the site and publishes it to nginx.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
python3 tools/build.py --src src --out public
sudo rsync -a --delete --chmod=D755,F644 public/ /var/www/html/
echo "deployed $(git rev-parse --short HEAD) -> /var/www/html"
