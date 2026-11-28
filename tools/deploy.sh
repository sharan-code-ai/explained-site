#!/usr/bin/env bash
# Run on the VM:  bash ~/explained-site/tools/deploy.sh
# Pulls the latest pages from GitHub, rebuilds the site, publishes it to nginx and updates the search index.
set -euo pipefail
cd "$(dirname "$0")/.."
git pull --ff-only
python3 tools/build.py --src src --out public
sudo rsync -a --delete --chmod=D755,F644 public/ /var/www/html/
if [ -x .venv/bin/python ]; then
  # embed any new or changed sections; if this fails the site still works with keyword search
  (cd tools && ../.venv/bin/python index.py --index ../public/search-index.json) || echo "indexing failed: keyword search still works"
fi
echo "deployed $(git rev-parse --short HEAD) -> /var/www/html"
