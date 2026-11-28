#!/usr/bin/env bash
# One-time setup on the VM:
#   curl -sL https://raw.githubusercontent.com/sharan-code-ai/explained-site/main/tools/bootstrap.sh | bash
set -euo pipefail
sudo DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get install -y git rsync python3-bs4
[ -d "$HOME/explained-site" ] || git clone https://github.com/sharan-code-ai/explained-site.git "$HOME/explained-site"
bash "$HOME/explained-site/tools/deploy.sh"
