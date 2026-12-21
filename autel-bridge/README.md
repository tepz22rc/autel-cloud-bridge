# Autel Bridge

Layanan **API tanpa UI** yang membungkus Autel Cloud API untuk drone **EVO Max 4T**. Bridge menjadi satu-satunya pintu antara remote/drone dan aplikasi lain:

```
Drone ⇄ Remote (app UAV, Cloud Service) ⇄ MQTT/RTMP/S3 ⇄ [ AUTEL BRIDGE ] ⇄ REST + WebSocket + Video ⇄ Command Center
                                                                          ⇄ Field Dashboard (uji lapangan)
```

Klien bridge:
- **Sistem command center**: dibangun oleh tim command center memakai `docs/INTEGRATION.md`.
- **Field Dashboard** (paket terpisah `field-dashboard`): aplikasi uji drone untuk tim lapangan, dan sekaligus contoh referensi pemakaian API.

## Isi layanan
| Komponen | Fungsi |
|---|---|
| `bridge` (FastAPI, port 8000) | API v1, WebSocket, Swagger `/api/docs`, health `/api/v1/health`, file misi untuk remote |
| `mosquitto` (1883) | MQTT broker untuk remote (Cloud Service) dan jalur DRC |
| `mediamtx` (1935 masuk; 8554/8888/8889 keluar) | Video RTMP dari remote, diteruskan sebagai RTSP, HLS, dan WebRTC |
| `minio` (9000) | Penyimpanan foto/video yang di-upload remote |

Fitur API (mencakup seluruh modul Autel Enterprise Cloud API, lihat lampiran `docs/INTEGRATION.md`): perangkat & telemetri, kendali terbang (dengan kunci per operator), **rute multi-titik**, kamera & gimbal (mode, lensa simpan, speaker), live video, joystick DRC, misi waypoint (WPML), AI target recognition, marker bersama command center ⇄ pilot, situational awareness, media, HMS, properti perangkat, pengguna/peran/API key, dan audit log.

Simulator dan contoh kode untuk programmer ada di folder `autel-bridge-devkit/` (satu repo).

## Instalasi (DigitalOcean / server Linux)
```bash
scp -r autel-bridge root@IP_SERVER:~/
ssh root@IP_SERVER
cd autel-bridge && sudo bash setup.sh
```
Script ini memasang Docker, membuat password di `.env`, membuka firewall, dan menjalankan layanan. Kalau ada aplikasi uji lama (`autel-cloud-test`), aplikasi itu dimatikan dan password remote-nya dipakai ulang.

Port yang perlu terbuka: TCP 1883, 1935, 8000, 8554, 8888, 8889, 9000 dan UDP 8189.

## Setelah instalasi
1. Cek `http://IP:8000/api/v1/health`.
2. Akun `admin` (password `ADMIN_PASS` di `.env`) dipakai untuk login di Field Dashboard atau di Swagger (`/api/docs` → `POST /api/v1/auth/login` → tombol *Authorize*).
3. Buat pengguna (pilot/viewer) dan **API key untuk command center**, lewat halaman admin Field Dashboard atau lewat API `POST /api/v1/users` dan `POST /api/v1/api-keys`.
4. Di remote: menu **Cloud Service**, isi `IP` port `1883`, username `rc01`, password `MQTT_RC_PASS`.

## Development
```bash
bash dev-setup-mac.sh                     # jalankan bridge di Mac (Docker Desktop)
python ../autel-bridge-devkit/fake_remote.py --host localhost --user rc01 --password rcpass123   # remote palsu
```
Setelah mengubah kode: `docker compose up -d --build bridge`. Log: `docker compose logs -f bridge`.

## Hal yang perlu diverifikasi di unit asli
Fitur-fitur ini dibuat sesuai dokumentasi Autel, tapi belum dicoba di drone sungguhan:
- **File misi**: enum drone `11000/0`, payload dari `payload_index`. Bisa diatur lewat `WPML_*` di `.env`.
- **DRC**: lewat broker yang sama, dengan akun `drc`.
- **Upload media**: lewat MinIO dengan `provider: minio`.
- **`status_reply`**: memakai `{"result":0}`.

Kalau ada perintah yang dibalas `result` bukan 0, catat kodenya.

## Operasional
```bash
docker compose ps
docker compose logs -f bridge
docker compose logs -f mosquitto
sudo bash setup.sh                       # update ke versi baru (password tetap)
cp -r data data-backup-$(date +%F)       # backup database + media
```

## Keamanan (sebelum operasional)
HTTPS + MQTT TLS, password publish RTMP, VPN atau whitelist IP, `CORS_ORIGINS` diisi alamat command center dan Field Dashboard, dan isi `.env` tidak dibagikan.
