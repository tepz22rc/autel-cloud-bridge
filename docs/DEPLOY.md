# Deploy ke Server

Berlaku untuk droplet DigitalOcean maupun server on-prem Ubuntu 22.04/24.04.

## Kebutuhan server
- Ubuntu 22.04 / 24.04, akses root.
- RAM **minimal 1 GB**. Dengan 512 MB wajib tambah swap (lihat di bawah).
- Port terbuka: **TCP 22, 1883, 1935, 8000, 8080, 8554, 8888, 8889, 9000** dan **UDP 8189**.
  - `setup.sh` membuka port di firewall Ubuntu (ufw).
  - Kalau memakai **Cloud Firewall DigitalOcean** atau firewall jaringan kantor, buka juga di sana.

## Instalasi pertama

```bash
# di server
apt update && apt install -y git
git clone <URL-REPO> ~/autel-cloud-bridge      # atau upload folder repo dengan scp
cd ~/autel-cloud-bridge

# RAM 512 MB? tambah swap 2 GB dulu
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
echo '/swapfile none swap sw 0 0' >> /etc/fstab

# bridge
cd autel-bridge && sudo bash setup.sh

# dashboard (opsional)
cd ../field-dashboard && sudo bash setup.sh http://IP_SERVER:8000
```

Clone dari repo private butuh akses GitHub di server: pakai *deploy key* (Settings → Deploy keys) atau personal access token.

## Cek

```bash
cd ~/autel-cloud-bridge/autel-bridge
docker compose ps                              # mosquitto, mediamtx, minio, bridge: Up
curl http://localhost:8000/api/v1/health       # "status":"ok", "broker_connected":true
```
Dashboard: `http://IP_SERVER:8080`. Login `admin` + `ADMIN_PASS` dari `.env`.

## Sambungkan remote
UAV app → **Cloud Service**:

| Kolom | Isi |
|---|---|
| Server | IP server |
| Port | 1883 |
| Username | `rc01` (`MQTT_RC_USER`) |
| Password | `MQTT_RC_PASS` dari `.env` |

`devices_online` di health berubah menjadi 1 bila berhasil.

## Pindah dari instalasi zip lama (`~/autel-bridge`)
Server yang dulu dipasang dari file zip bisa pindah ke repo tanpa mengulang pengaturan remote:
```bash
cd ~/autel-bridge && docker compose down
git clone <URL-REPO> ~/autel-cloud-bridge
cp ~/autel-bridge/.env ~/autel-cloud-bridge/autel-bridge/
cp -a ~/autel-bridge/data ~/autel-cloud-bridge/autel-bridge/
cd ~/autel-cloud-bridge/autel-bridge && sudo bash setup.sh
cd ~/field-dashboard && docker compose down
cd ~/autel-cloud-bridge/field-dashboard && sudo bash setup.sh http://IP_SERVER:8000
```
Setelah semuanya jalan, folder `~/autel-bridge` dan `~/field-dashboard` boleh dihapus.

## Update ke versi baru

```bash
cd ~/autel-cloud-bridge && git pull
cd autel-bridge && docker compose up -d --build
cd ../field-dashboard && docker compose up -d --build
```
`.env` dan data di `autel-bridge/data/` tidak tersentuh.

## Tugas admin

**Ganti password admin** (akun sudah ada di database, jadi mengubah `.env` saja tidak cukup):
```bash
cd ~/autel-cloud-bridge/autel-bridge
docker compose exec bridge python -c "import db,security; db.x('UPDATE users SET pw_hash=? WHERE username=?', (security.hash_pw('PASSWORD-BARU'),'admin')); print('OK')"
```

**Ganti password remote:**
```bash
sed -i 's/^MQTT_RC_PASS=.*/MQTT_RC_PASS=PASSWORD-BARU/' .env
sudo bash setup.sh          # memperbarui akun mosquitto
```
Lalu isi password baru di menu Cloud Service remote.

**Perketat batas terbang (misal untuk demo):**
```bash
sed -i 's/^LIMIT_MAX_HEIGHT=.*/LIMIT_MAX_HEIGHT=30/; s/^LIMIT_MAX_DISTANCE=.*/LIMIT_MAX_DISTANCE=150/; s/^LIMIT_MAX_SPEED=.*/LIMIT_MAX_SPEED=5/' .env
docker compose up -d bridge
```

**Log:** `docker compose logs -f bridge` (atau `mosquitto`, `mediamtx`).

**Backup:** salin `autel-bridge/.env` dan folder `autel-bridge/data/` (database, misi, media).

## Masalah yang pernah terjadi

| Gejala | Penyebab | Solusi |
|---|---|---|
| `setup.sh` berhenti setelah "Membuat konfigurasi .env" | bug pipefail (sudah diperbaiki di v0.1.0) | pakai versi terbaru |
| `pull access denied for minio/mc` | MinIO menghapus image dari Docker Hub | sudah diganti `pgsty/minio` / `pgsty/mc` di v0.1.0 |
| Build gagal / server hang | RAM 512 MB | tambah swap 2 GB |
| `port is already allocated` | aplikasi lain memakai port yang sama | `docker ps`, hentikan aplikasi itu |
| Remote tidak online | password salah / port 1883 tertutup / remote tanpa internet | cek `docker compose logs mosquitto`; tes `nc -vz IP 1883` dari laptop |
| Tombol Takeoff/Flyto abu-abu | drone belum dapat GPS | bawa ke tempat terbuka, tunggu GPS terkunci |
| Peringatan "world readable permissions" dari mosquitto | file passwd 644 | aman diabaikan |
