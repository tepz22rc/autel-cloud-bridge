#!/usr/bin/env bash
# Pasang Field Dashboard (aplikasi uji lapangan, terpisah dari bridge).
# Pemakaian:  sudo bash setup.sh http://ALAMAT-BRIDGE:8000
set -euo pipefail
cd "$(dirname "$0")"
command -v docker >/dev/null 2>&1 || curl -fsSL https://get.docker.com | sh
if [ ! -f .env ]; then
  URL="${1:-}"
  [ -z "$URL" ] && read -rp "Alamat bridge (mis. http://68.183.189.156:8000): " URL
  printf "BRIDGE_URL=%s\nDASHBOARD_PORT=8080\n" "$URL" > .env
fi
set -a; source .env; set +a
command -v ufw >/dev/null 2>&1 && ufw allow "${DASHBOARD_PORT}/tcp" >/dev/null || true
docker compose up -d --build
IP=$(curl -fsSL --max-time 3 http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address 2>/dev/null || hostname -I | awk '{print $1}')
echo
echo "Field Dashboard: http://${IP}:${DASHBOARD_PORT}   (bridge default: ${BRIDGE_URL})"
echo "Login memakai akun pengguna di bridge."
