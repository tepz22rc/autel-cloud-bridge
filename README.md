# Autel Cloud Bridge

Sistem untuk mengendalikan drone **Autel EVO Max 4T** dari server sendiri, lewat **Autel Cloud API** di remote controller (aplikasi UAV → Cloud Service).

```
Drone ⇄ Remote (app UAV, Cloud Service) ⇄ MQTT / RTMP / S3 ⇄ [ AUTEL BRIDGE ] ⇄ REST + WebSocket + Video ⇄ Command Center
                                                                            ⇄ Field Dashboard (uji lapangan)
```

## Isi repo

| Folder | Isi | Dipasang di server? |
|---|---|---|
| [`autel-bridge/`](autel-bridge/) | Layanan API (FastAPI) + MQTT broker + server video + penyimpanan media. Inti sistem. | Ya |
| [`field-dashboard/`](field-dashboard/) | Aplikasi web untuk uji lapangan, sekaligus contoh pemakaian API. | Ya (opsional) |
| [`autel-bridge-devkit/`](autel-bridge-devkit/) | Simulator remote + drone, contoh kode klien. Untuk programmer. | **Tidak** |
| [`docs/`](docs/) | Panduan deploy, uji lapangan, dan arsitektur. | – |

Dokumen penting:
- **Integrasi API untuk tim command center:** [`autel-bridge/docs/INTEGRATION.md`](autel-bridge/docs/INTEGRATION.md)
- **Deploy ke server (DigitalOcean / on-prem):** [`docs/DEPLOY.md`](docs/DEPLOY.md)
- **Uji lapangan dengan drone asli:** [`docs/FIELD-TEST.md`](docs/FIELD-TEST.md)
- **Cara kerja tim (branch, PR, aturan):** [`CONTRIBUTING.md`](CONTRIBUTING.md)

## Mulai development (Mac / Linux)

Kebutuhan: **Docker Desktop**, **Python 3.12**, **VS Code**, **Git**.

```bash
git clone <URL-REPO> autel-cloud-bridge
cd autel-cloud-bridge
code .                      # buka di VS Code, lalu klik "Install" pada rekomendasi extension
make setup                  # buat .env dev + venv Python + jalankan semua layanan di Docker
make sim                    # (terminal lain) jalankan remote + drone palsu
```

Lalu buka:
- Swagger API: http://localhost:8000/api/docs (login `admin` / `admin12345`)
- Field Dashboard: `make dashboard`, lalu buka http://localhost:8080 dan isi alamat bridge `http://localhost:8000`

Perintah lain: `make help`.

### Debug bridge di VS Code (breakpoint)
1. `make infra` — hanya menjalankan MQTT, video, dan MinIO di Docker (tanpa container bridge).
2. VS Code → tab **Run and Debug** → pilih **Bridge (uvicorn, debug)** → tekan F5.
3. Jalankan simulator: konfigurasi **Simulator remote (fake_remote)** atau `make sim`.

Bridge yang jalan di VS Code memakai `autel-bridge/.env` yang sama, dengan alamat layanan diganti ke `localhost`.

## Struktur kode bridge (ringkas)

| File | Tugas |
|---|---|
| `app/main.py` | Semua endpoint REST `/api/v1/...` dan WebSocket |
| `app/bridge.py` | Klien MQTT ke remote: kirim perintah, terima telemetri/event, loop DRC |
| `app/routes.py` | Rute multi-titik (fly_to_point berurutan) |
| `app/wpml.py` | Pembuat file misi waypoint (.kmz) |
| `app/security.py` | Login, JWT, API key, peran |
| `app/db.py` | SQLite |
| `app/errors.py` + `error_codes.json` | Arti kode error Autel |
| `app/hms.py` | Arti kode peringatan kesehatan drone (HMS) |
| `app/mapshare.py` | Marker peta bersama + endpoint app pilot (eksperimental) |
| `app/config.py` | Semua konfigurasi dari `.env` |

Penjelasan lebih lengkap: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Status

Versi **0.1.0** (lihat [`CHANGELOG.md`](CHANGELOG.md)). Sudah terbukti di drone asli: koneksi remote ke server dan telemetri. Fitur terbang, DRC, misi, media, dan AI dibuat sesuai dokumentasi Autel dan sudah diuji dengan simulator, tapi masih harus dibuktikan di lapangan (lihat tracker di `docs/FIELD-TEST.md`).

## Keamanan
- **Jangan pernah commit file `.env`** atau `mosquitto/passwd`. Keduanya sudah ada di `.gitignore`.
- Repo ini sebaiknya **private** di GitHub.
- Perubahan pada STOP / RTH / emergency stop / batas terbang harus direview minimal satu orang lain (lihat `CONTRIBUTING.md`).

© Sangkuriang Research and Development 2026.
