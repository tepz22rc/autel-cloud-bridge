#!/usr/bin/env bash
# Instalasi / update Autel Bridge (layanan API, tanpa dashboard) di Ubuntu (DigitalOcean droplet).
# Jalankan dari folder proyek:  sudo bash setup.sh
# Aman dijalankan ulang: password yang sudah ada di .env tidak diubah.
set -euo pipefail
cd "$(dirname "$0")"

say() { echo -e "\n==> $*"; }

# 1. Docker
if ! command -v docker >/dev/null 2>&1; then
  say "Memasang Docker"
  curl -fsSL https://get.docker.com | sh
fi

# 2. Matikan aplikasi uji lama (port sama) bila ada
if [ -f "$HOME/autel-cloud-test/docker-compose.yml" ]; then
  say "Mematikan aplikasi uji lama (autel-cloud-test)"
  (cd "$HOME/autel-cloud-test" && docker compose down) || true
fi

# 3. .env (password dibuat sekali)
PUBLIC_IP=$(curl -fsSL --max-time 3 http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address 2>/dev/null || curl -fsSL https://ifconfig.me)
gen() { set +o pipefail; tr -dc 'A-Za-z0-9' </dev/urandom | head -c "${1:-24}"; }
if [ ! -f .env ]; then
  say "Membuat konfigurasi .env"
  RC_USER=rc01; RC_PASS=$(gen 20)
  # Pakai ulang akun remote dari aplikasi uji supaya remote tidak perlu diisi ulang
  if [ -f "$HOME/autel-cloud-test/.env" ]; then
    OLD_RC_PASS=$(grep -E '^MQTT_RC_PASS=' "$HOME/autel-cloud-test/.env" | cut -d= -f2- || true)
    [ -n "${OLD_RC_PASS:-}" ] && RC_PASS="$OLD_RC_PASS"
  fi
  cat > .env <<EOF
# ---- umum
PUBLIC_HOST=${PUBLIC_IP}
APP_BASE_URL=http://${PUBLIC_IP}:8000
CORS_ORIGINS=*
# ---- login admin pertama
ADMIN_USER=admin
ADMIN_PASS=$(gen 16)
JWT_SECRET=$(gen 48)
# ---- MQTT
MQTT_SERVER_PASS=$(gen 24)
MQTT_RC_USER=${RC_USER}
MQTT_RC_PASS=${RC_PASS}
DRC_MQTT_USER=drc
DRC_MQTT_PASS=$(gen 24)
# ---- MinIO (media)
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=$(gen 24)
S3_UPLOAD_KEY=rcupload
S3_UPLOAD_SECRET=$(gen 32)
# ---- batas keamanan
LIMIT_MAX_HEIGHT=120
LIMIT_MAX_DISTANCE=1000
LIMIT_MAX_SPEED=12
# ---- file misi WPML (ubah hanya bila remote menolak file misi)
WPML_DRONE_ENUM=11000
WPML_DRONE_SUB=0
WPML_PAYLOAD_ENUM=0
EOF
  chmod 600 .env
fi
set -a; source .env; set +a

# 4. Akun MQTT
say "Menyiapkan akun MQTT (server, remote, DRC)"
: > mosquitto/passwd
docker run --rm -v "$PWD/mosquitto:/m" eclipse-mosquitto:2 sh -c \
  "mosquitto_passwd -b /m/passwd server '${MQTT_SERVER_PASS}' && \
   mosquitto_passwd -b /m/passwd '${MQTT_RC_USER}' '${MQTT_RC_PASS}' && \
   mosquitto_passwd -b /m/passwd '${DRC_MQTT_USER}' '${DRC_MQTT_PASS}' && chmod 644 /m/passwd"

# 5. Firewall
if command -v ufw >/dev/null 2>&1; then
  say "Membuka port firewall"
  ufw allow OpenSSH >/dev/null
  for p in 1883/tcp 1935/tcp 8000/tcp 8888/tcp 8889/tcp 8189/udp 8554/tcp 9000/tcp; do ufw allow $p >/dev/null; done
  ufw --force enable >/dev/null
fi

# 6. Jalankan
mkdir -p data/app data/minio
say "Membangun dan menjalankan layanan (beberapa menit pada run pertama)"
docker compose up -d --build
docker compose restart mosquitto >/dev/null

cat <<EOF

==================================================================
 Autel Bridge sudah berjalan (layanan API, tanpa UI).

 API        : http://${PUBLIC_HOST}:8000
 API docs   : http://${PUBLIC_HOST}:8000/api/docs
 Health     : http://${PUBLIC_HOST}:8000/api/v1/health
 Akun admin : ${ADMIN_USER} / (lihat ADMIN_PASS di .env)
 Dashboard uji lapangan dipasang terpisah (paket field-dashboard).

 Isi di menu Cloud Service remote:
   Alamat   : ${PUBLIC_HOST}  port 1883
   Username : ${MQTT_RC_USER}
   Password : (lihat MQTT_RC_PASS di .env)

 Semua password tersimpan di:  $(pwd)/.env   (perintah: cat .env)
 Jangan bagikan isi .env ke chat atau email.
==================================================================
EOF
