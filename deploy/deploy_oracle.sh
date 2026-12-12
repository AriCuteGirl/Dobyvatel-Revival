#!/usr/bin/env bash
# Deploy/update the emulator while preserving accounts and settings.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${DOBYVATEL_ENV_FILE:-deploy/deploy.env}"
[ -f "$ENV_FILE" ] && . "$ENV_FILE"
HOST="${DOBYVATEL_HOST:?set DOBYVATEL_HOST in deploy/deploy.env}"
KEY="${DOBYVATEL_KEY:-$HOME/.ssh/id_ed25519}"
# An empty public host makes the server answer with the address each client used.
PUBLIC_HOST="${DOBYVATEL_PUBLIC_HOST-${HOST#*@}}"
CHECK_HOST="${PUBLIC_HOST:-${HOST#*@}}"
PORT="${DOBYVATEL_PORT:-18080}"
SSH=(/usr/bin/ssh -i "$KEY" -o StrictHostKeyChecking=accept-new)

"${SSH[@]}" "$HOST" 'mkdir -p ~/dobyvatel-server/data'
# Stream over SSH: some hosts (DietPi/Dropbear) have no SFTP server for scp.
tar -C server -cf - dobyvatel_server.py admin.py web.py admin_ui manage.py questions_cz.json |
  "${SSH[@]}" "$HOST" 'tar -C ~/dobyvatel-server -xf -'
# Browser version (/web/): needs the local client copy, patched overrides and
# Ruffle, so it is only shipped when the build inputs exist (DOBYVATEL_WEB=0 skips).
if [ "${DOBYVATEL_WEB:-1}" != 0 ] && [ -f web-revival/build/trclient11_web.swf ] && [ -d web-revival/ruffle ]; then
  SITE="$(mktemp -d)"
  python3 web-revival/build_site.py "$SITE/web" >/dev/null
  # Only changed files, throttled and at idle priority: copying the whole
  # ~85 MB site in one go froze a Raspberry Pi Zero 2 W.
  rsync -rt --delete --bwlimit="${DOBYVATEL_WEB_BWLIMIT:-2500}" -e "${SSH[*]}" \
    --rsync-path="nice -n 19 ionice -c3 rsync" "$SITE/web/" "$HOST:dobyvatel-server/web/"
  rm -rf "$SITE"
  echo "Browser version deployed: http://$CHECK_HOST:$PORT/web/"
fi
"${SSH[@]}" "$HOST" 'cat > ~/dobyvatel-server/settings.defaults.json' < server/settings.json
"${SSH[@]}" "$HOST" "PUBLIC_HOST='$PUBLIC_HOST' PORT='$PORT' bash -s" <<'REMOTE'
set -euo pipefail
USER_NAME="$(id -un)"; HOME_DIR="$HOME"
# Add newly introduced defaults without replacing values selected in Server Manager.
python3 - <<'PY'
import json, os
root = os.path.expanduser('~/dobyvatel-server')
defaults_path = os.path.join(root, 'settings.defaults.json')
settings_path = os.path.join(root, 'settings.json')
with open(defaults_path, encoding='utf-8') as fh: defaults = json.load(fh)
try:
    with open(settings_path, encoding='utf-8') as fh: settings = json.load(fh)
except FileNotFoundError:
    settings = {}
for key, value in defaults.items(): settings.setdefault(key, value)
temp = settings_path + '.tmp'
with open(temp, 'w', encoding='utf-8') as fh: json.dump(settings, fh, indent=2, sort_keys=True)
os.chmod(temp, 0o600); os.replace(temp, settings_path)
os.remove(defaults_path)
PY
sudo tee /etc/systemd/system/dobyvatel.service >/dev/null <<UNIT
[Unit]
Description=Dobyvatel revival server
After=network-online.target
Wants=network-online.target

[Service]
User=${USER_NAME}
WorkingDirectory=${HOME_DIR}/dobyvatel-server
Environment=DOBYVATEL_BIND=0.0.0.0
Environment=DOBYVATEL_PORT=${PORT}
Environment=DOBYVATEL_PUBLIC_HOST=${PUBLIC_HOST}
Environment=DOBYVATEL_PUBLIC_PORT=${PORT}
Environment=DOBYVATEL_DATA_DIR=${HOME_DIR}/dobyvatel-server/data
ExecStart=/usr/bin/python3 -u ${HOME_DIR}/dobyvatel-server/dobyvatel_server.py
Restart=always
RestartSec=3
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=${HOME_DIR}/dobyvatel-server/data
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
MemoryMax=300M

[Install]
WantedBy=multi-user.target
UNIT
if command -v iptables >/dev/null && ! sudo iptables -C INPUT -p tcp --dport "$PORT" -j ACCEPT 2>/dev/null; then
  pos="$(sudo iptables -L INPUT --line-numbers -n | awk '/REJECT/{print $1; exit}')"
  sudo iptables -I INPUT "${pos:-1}" -p tcp --dport "$PORT" -j ACCEPT
  sudo netfilter-persistent save >/dev/null 2>&1 || sudo sh -c 'iptables-save > /etc/iptables/rules.v4' 2>/dev/null || true
fi
sudo systemctl daemon-reload
sudo systemctl enable --now dobyvatel.service
sudo systemctl restart dobyvatel.service
sleep 2
curl -fsS "http://127.0.0.1:${PORT}/health"
REMOTE
if curl -fsS --max-time 8 "http://${CHECK_HOST}:${PORT}/health"; then
  echo
  echo "Deployed and reachable at ${CHECK_HOST}:${PORT}."
else
  echo
  echo "The service is deployed, but ${CHECK_HOST}:${PORT} is not reachable from here."
  echo "Check the host or cloud firewall for TCP ${PORT}."
fi
