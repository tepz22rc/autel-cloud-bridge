# Changelog

## [0.1.0] – 2026-12-18
Rilis awal sebagai satu repo.

### Bridge
- API REST + WebSocket untuk semua modul Autel Enterprise Cloud API yang berlaku untuk remote (RC): perangkat & telemetri, kendali terbang dengan kunci per operator, rute multi-titik, kamera & gimbal, live video (RTSP/HLS/WebRTC), joystick DRC, misi waypoint (WPML), AI target recognition, media (MinIO), HMS, properti perangkat, marker peta, pengguna/peran/API key, audit log.
- Penjelasan kode error Autel (325 kode) di setiap respons (`result_text`) dan endpoint `GET /api/v1/errors`.
- Batas tinggi/jarak/kecepatan di server.

### Perbaikan dari uji instalasi di DigitalOcean
- `setup.sh` berhenti diam-diam saat membuat password (bug `pipefail`). Sudah diperbaiki.
- Image `minio/minio` dan `minio/mc` sudah dihapus dari Docker Hub; diganti fork komunitas `pgsty/minio` dan `pgsty/mc`.

### Repo
- Konfigurasi VS Code (debug bridge, simulator, test), Makefile, unit test, GitHub Actions CI.
- Bridge bisa dijalankan dari VS Code di luar Docker (fallback `MQTT_SERVER_PASS`, `MINIO_ROOT_*` di `config.py`).

### Sudah terbukti di drone asli
- Remote tersambung ke server (Cloud Service), telemetri masuk.

### Belum terbukti di drone asli
- Takeoff/flyto/RTH dari server, DRC, rute multi-titik, misi WPML, upload media, AI, endpoint app pilot. Lihat `docs/FIELD-TEST.md`.
