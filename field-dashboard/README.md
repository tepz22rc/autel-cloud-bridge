# Field Dashboard

Aplikasi web untuk **tim lapangan** menguji drone EVO Max 4T lewat **Autel Bridge**. Aplikasi ini terpisah dari bridge dan hanya memakai API publik bridge (REST + WebSocket), sama persis dengan yang dipakai sistem command center. Karena itu ia juga berguna sebagai **contoh referensi** bagi programmer command center.

Isi:
- **Operasi**: peta + telemetri, takeoff/terbang ke titik, STOP/RTH, live video, kamera & gimbal, joystick (DRC: keyboard/gamepad), log pesan
- **Misi**: editor waypoint di peta, simpan, unduh .kmz, jalankan/jeda/lanjut/batal
- **Media**, **Peringatan (HMS)**
- **Audit** dan **Pengguna & API key** (khusus admin)

Teknologi: HTML + JavaScript murni (tanpa build), Leaflet (disertakan offline). Semua logika ada di `web/app.js`.

## Instalasi dengan Docker (server mana pun)
```bash
scp -r field-dashboard root@IP_SERVER:~/
ssh root@IP_SERVER
cd field-dashboard && sudo bash setup.sh http://IP_BRIDGE:8000
```
Buka `http://IP_SERVER:8080`, lalu login dengan akun pengguna yang ada di bridge. Dashboard boleh dipasang di server yang sama dengan bridge (port 8080) atau di server lain.

## Tanpa Docker (laptop tim lapangan)
```bash
cd field-dashboard/web
python3 -m http.server 8080
```
Buka `http://localhost:8080` dan isi **Alamat bridge** di layar login.

## Mengganti bridge
Alamat bridge diisi di layar login dan diingat browser. Jadi satu dashboard bisa dipakai untuk bridge DigitalOcean (sandbox) maupun bridge on-premise. Alamat default diatur lewat `BRIDGE_URL` di `.env`.

## Catatan
- Bridge harus mengizinkan origin dashboard (`CORS_ORIGINS` di `.env` bridge; default `*`).
- Peta memakai tile Esri/OSM dari internet. Untuk jaringan tertutup, ganti URL tile di `initMap()` dan `initMMap()` (`web/app.js`) ke tile server lokal.
- Setelah mengubah file di `web/`: kalau pakai Docker, jalankan `docker compose up -d --build`. Kalau pakai `http.server`, cukup refresh browser.
