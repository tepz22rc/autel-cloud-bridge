# Autel Bridge DevKit

Paket untuk **programmer** yang membangun aplikasi di atas Autel Bridge, misalnya tim command center. Paket ini tidak dipasang di server produksi.

| File | Isi |
|---|---|
| `../autel-bridge/docs/INTEGRATION.md` | Panduan integrasi API v1: autentikasi, semua endpoint, WebSocket, contoh |
| `fake_remote.py` | Simulator remote + drone, supaya bisa ngoding tanpa drone asli |
| `examples/python_client.py` | Contoh alur lengkap: perangkat, live, kendali, rute multi-titik, WebSocket |
| `examples/curl_examples.sh` | Contoh pemanggilan dengan curl |

Referensi interaktif semua endpoint: `http://<BRIDGE>:8000/api/docs` (Swagger). Spesifikasi OpenAPI ada di `/api/openapi.json` dan bisa di-generate menjadi SDK untuk Java, C#, TypeScript, dan lainnya.

## Simulator remote
```bash
pip install paho-mqtt
python fake_remote.py --host <IP-bridge> --user <akun-MQTT-remote> --password <password>
```
Simulator ini menirukan remote yang sudah tersambung ke Cloud Service:
- mengirim posisi dan telemetri, dan "terbang" ke titik yang diperintahkan
- membalas semua perintah, merespons joystick DRC, dan mengirim contoh peringatan HMS serta deteksi AI
- `--fail-method fly_to_point --fail-code 319001` mensimulasikan perintah yang ditolak drone
- `--gateway` / `--drone` mengganti SN, dan beberapa simulator bisa dijalankan sekaligus untuk menguji multi-drone

**Hanya untuk bridge sandbox/development.** Kalau dijalankan ke bridge operasional, perangkat palsu akan muncul di daftar drone.

## Alur kerja yang disarankan
1. Minta API key (peran `pilot`) dan akun MQTT simulator ke admin bridge.
2. Jalankan `fake_remote.py` ke bridge sandbox.
3. Bangun fitur memakai `autel-bridge/docs/INTEGRATION.md` dan Swagger. Lihat juga `field-dashboard/web/app.js` sebagai contoh UI lengkap.
4. Uji bersama dengan drone asli bersama tim lapangan.
