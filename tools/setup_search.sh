#!/usr/bin/env bash
# One-time setup of semantic search on the VM:   bash ~/explained-site/tools/setup_search.sh
# It runs in the background and writes its progress to ~/setup.log  (check with: tail -n 20 ~/setup.log)
set -euo pipefail
if [ -z "${SETUP_BG:-}" ]; then
  SETUP_BG=1 nohup bash "$0" > "$HOME/setup.log" 2>&1 &
  echo "setup is running in the background. Check progress with:  tail -n 20 ~/setup.log"
  exit 0
fi

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ME="$(whoami)"
echo "== 1/5 system packages"
sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get install -y python3-venv python3-pip

echo "== 2/5 python environment ($REPO/.venv)"
[ -d "$REPO/.venv" ] || python3 -m venv "$REPO/.venv"
"$REPO/.venv/bin/pip" install --upgrade pip
"$REPO/.venv/bin/pip" install -r "$REPO/requirements-search.txt"

echo "== 3/5 nginx: gzip, /api proxy with a rate limit"
sudo cp -n /etc/nginx/sites-available/default /etc/nginx/sites-available/default.orig || true
sudo tee /etc/nginx/conf.d/explained-limits.conf > /dev/null <<'NGX'
limit_req_zone $binary_remote_addr zone=explained_api:10m rate=4r/s;
NGX
sudo tee /etc/nginx/sites-available/default > /dev/null <<'NGX'
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;
    root /var/www/html;
    index index.html;

    gzip on;
    gzip_vary on;
    gzip_min_length 1024;
    gzip_comp_level 5;
    gzip_types text/plain text/css text/xml application/javascript application/json image/svg+xml;

    location / {
        try_files $uri $uri/ =404;
    }

    location /api/ {
        limit_req zone=explained_api burst=12 nodelay;
        limit_req_status 429;
        proxy_pass http://127.0.0.1:8000/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 20s;
    }
}
NGX
if sudo nginx -t; then
  sudo systemctl reload nginx
else
  echo "nginx config test failed, restoring the original"
  sudo cp /etc/nginx/sites-available/default.orig /etc/nginx/sites-available/default
  sudo rm -f /etc/nginx/conf.d/explained-limits.conf
  exit 1
fi

echo "== 4/5 first index (downloads the embedding model, a few minutes on this small VM)"
bash "$REPO/tools/deploy.sh"

echo "== 5/5 search service"
sudo tee /etc/systemd/system/explained-search.service > /dev/null <<UNIT
[Unit]
Description=Explained semantic search API
After=network.target

[Service]
User=$ME
WorkingDirectory=$REPO/tools
ExecStart=$REPO/.venv/bin/python $REPO/tools/search_api.py
Restart=always
RestartSec=3
Nice=5
OOMScoreAdjust=300
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now explained-search
sudo systemctl restart explained-search
echo "waiting for the model to load..."
for i in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/health 2>/dev/null | grep -q '"model_loaded":true'; then break; fi
  sleep 3
done
curl -sS http://127.0.0.1:8000/health || true
echo
free -m
echo "SETUP FINISHED"
