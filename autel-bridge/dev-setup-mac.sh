#!/usr/bin/env bash
# Setup development lokal di Mac (butuh Docker Desktop yang sudah berjalan).
# Jalankan dari folder proyek:  bash dev-setup-mac.sh
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null || { echo "Install Docker Desktop dulu: https://www.docker.com/products/docker-desktop/"; exit 1; }

# IP Mac di Wi-Fi, supaya remote asli di jaringan yang sama juga bisa tersambung
LAN_IP=$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk "{print \$1}" || echo localhost)
[ -z "$LAN_IP" ] && LAN_IP=localhost
gen() { set +o pipefail; LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "${1:-24}"; }

if [ ! -f .env ]; then
  cat > .env <<EOF
PUBLIC_HOST=${LAN_IP}
APP_BASE_URL=http://${LAN_IP}:8000
CORS_ORIGINS=*
ADMIN_USER=admin
ADMIN_PASS=admin12345
JWT_SECRET=$(gen 48)
MQTT_SERVER_PASS=$(gen 24)
MQTT_RC_USER=rc01
MQTT_RC_PASS=rcpass123
DRC_MQTT_USER=drc
DRC_MQTT_PASS=$(gen 24)
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=$(gen 24)
S3_UPLOAD_KEY=rcupload
S3_UPLOAD_SECRET=$(gen 32)
LIMIT_MAX_HEIGHT=120
LIMIT_MAX_DISTANCE=1000
LIMIT_MAX_SPEED=12
WPML_DRONE_ENUM=11000
WPML_DRONE_SUB=0
WPML_PAYLOAD_ENUM=0
EOF
  echo "==> .env dibuat (login dev: admin / admin12345)"
fi
set -a; source .env; set +a

: > mosquitto/passwd
docker run --rm -v "$PWD/mosquitto:/m" eclipse-mosquitto:2 sh -c \
  "mosquitto_passwd -b /m/passwd server '${MQTT_SERVER_PASS}' && \
   mosquitto_passwd -b /m/passwd '${MQTT_RC_USER}' '${MQTT_RC_PASS}' && \
   mosquitto_passwd -b /m/passwd '${DRC_MQTT_USER}' '${DRC_MQTT_PASS}' && chmod 644 /m/passwd"

mkdir -p data/app data/minio
docker compose up -d --build
docker compose restart mosquitto >/dev/null

cat <<EOF

Siap.
  Bridge API: http://localhost:8000/api/docs   (admin / ${ADMIN_PASS})
  Dashboard : cd ../field-dashboard/web && python3 -m http.server 8080
              buka http://localhost:8080, isi alamat bridge http://localhost:8000
  Simulator : python3 -m venv .venv && source .venv/bin/activate && pip install paho-mqtt
              python ../autel-bridge-devkit/fake_remote.py --host localhost --user ${MQTT_RC_USER} --password ${MQTT_RC_PASS}
EOF
