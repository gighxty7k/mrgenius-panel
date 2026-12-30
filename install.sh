#!/usr/bin/env bash
# MrGenius PANEL installer (Ubuntu/Debian, run as root)
set -euo pipefail
[ "$EUID" -eq 0 ] || { echo "با root اجرا کنید"; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
DIR=/opt/mrgenius-panel

apt-get update
apt-get install -y python3-venv curl openssl certbot openssh-client
bash -c "$(curl -L https://github.com/XTLS/Xray-install/raw/main/install-release.sh)" @ install

mkdir -p "$DIR"
cp "$SRC/app.py" "$SRC/index.html" "$DIR/"
python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install fastapi uvicorn qrcode

if [ ! -f "$DIR/settings.json" ]; then
  read -rp "IP یا دامنه سرور: " HOST
  read -rp "SNI برای Reality [www.microsoft.com]: " SNI
  KEYS="$(xray x25519)"
  PRIV="$(echo "$KEYS" | sed -n 1p | awk '{print $NF}')"
  PUB="$(echo "$KEYS" | sed -n 2p | awk '{print $NF}')"
  PASS="$(openssl rand -hex 12)"
  umask 077
  cat > "$DIR/settings.json" <<JSON
{"host":"$HOST","port":443,"sni":"${SNI:-www.microsoft.com}",
 "private_key":"$PRIV","public_key":"$PUB","short_id":"$(openssl rand -hex 8)",
 "admin_user":"admin","admin_pass":"$PASS"}
JSON
  echo "نام کاربری: admin    رمز: $PASS"
fi

read -rp "دامنه برای HTTPS (خالی = بدون دامنه): " DOMAIN
read -rp "توکن ربات تلگرام (خالی = بدون تغییر): " TG
[ -z "$TG" ] || read -rp "آیدی عددی ادمین تلگرام: " TGID
if [ -n "$DOMAIN" ]; then
  certbot certonly --standalone -d "$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --deploy-hook "systemctl restart mrgenius"
fi
DOMAIN="$DOMAIN" TG="$TG" TGID="${TGID:-}" python3 - "$DIR/settings.json" <<'PY'
import json, os, sys
p = sys.argv[1]; c = json.load(open(p)); d = os.environ["DOMAIN"]
if d:
    c.update(cert=f"/etc/letsencrypt/live/{d}/fullchain.pem", key=f"/etc/letsencrypt/live/{d}/privkey.pem", sub_base=f"https://{d}:2096")
elif not c.get("cert"):
    c["sub_base"] = f"http://{c['host']}:2096"
else:
    c.setdefault("sub_base", f"https://{c['cert'].split('/')[-2]}:2096")
if os.environ["TG"]:
    c.update(tg_token=os.environ["TG"], tg_admin=os.environ["TGID"])
json.dump(c, open(p, "w"))
PY

cat > /etc/systemd/system/mrgenius.service <<UNIT
[Unit]
Description=MrGenius PANEL
After=network.target
[Service]
WorkingDirectory=$DIR
ExecStart=$DIR/venv/bin/python app.py
Restart=always
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable mrgenius
systemctl restart mrgenius
echo "نصب شد."
