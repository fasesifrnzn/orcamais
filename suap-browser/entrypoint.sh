#!/bin/bash
set -euo pipefail

: "${SUAP_BROWSER_API_TOKEN:?Defina SUAP_BROWSER_API_TOKEN}"
: "${SUAP_BROWSER_VNC_PASSWORD:?Defina SUAP_BROWSER_VNC_PASSWORD}"

mkdir -p /data/profile
x11vnc -storepasswd "$SUAP_BROWSER_VNC_PASSWORD" /data/vnc.pass >/dev/null
Xvfb :99 -screen 0 1440x900x24 -ac +extension RANDR >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
fluxbox >/tmp/fluxbox.log 2>&1 &
sleep 2

CHROME_BIN="$(find /ms-playwright -type f \( -path '*/chrome-linux/chrome' -o -path '*/chrome-linux64/chrome' \) | head -n 1)"
if [ -z "$CHROME_BIN" ]; then echo "Chromium não encontrado na imagem Playwright" >&2; exit 1; fi
"$CHROME_BIN" --no-sandbox --disable-dev-shm-usage --disable-gpu \
  --remote-debugging-address=0.0.0.0 --remote-debugging-port=9222 \
  --user-data-dir=/data/profile --no-first-run --no-default-browser-check \
  --window-size=1440,900 https://suap.ifrn.edu.br/ >/tmp/chromium.log 2>&1 &

x11vnc -display :99 -forever -shared -rfbauth /data/vnc.pass -rfbport 5900 -localhost >/tmp/x11vnc.log 2>&1 &
websockify --web=/usr/share/novnc/ 6080 localhost:5900 >/tmp/novnc.log 2>&1 &

exec uvicorn server:app --host 0.0.0.0 --port 8000
