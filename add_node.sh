#!/usr/bin/env bash
# روی سرور اصلی اجرا شود: bash add_node.sh NODE_IP
set -euo pipefail
NODE="${1:?IP سرور جدید را بدهید}"
[ -f ~/.ssh/id_ed25519 ] || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519
ssh-copy-id -i ~/.ssh/id_ed25519.pub "root@$NODE"
ssh "root@$NODE" 'apt-get update && apt-get install -y curl && bash -c "$(curl -L https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install'
echo "حالا سرور را در پنل، بخش سرورها، اضافه کنید."
