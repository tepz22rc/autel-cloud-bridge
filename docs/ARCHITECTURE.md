# Arsitektur

```
                 ┌──────────────── server (Docker) ─────────────────┐
 Drone ⇄ Remote ─┼─ MQTT 1883 ──► mosquitto ◄──► bridge (FastAPI) ──┼─► REST /api/v1  ─► Command Center
   (app UAV,     │                                   │   ▲          │   WebSocket       ─► Field Dashboard
  Cloud Service) ├─ RTMP 1935 ──► mediamtx ──────────┼───┼──────────┼─► RTSP 8554 / HLS 8888 / WebRTC 8889
                 └─ S3   9000 ──► minio ◄────────────┘   │          │
                                                SQLite (data/app.db)│
                 └──────────────────────────────────────────────────┘
```

## Alur sebuah perintah (contoh: terbang ke titik)
1. Klien memanggil `POST /api/v1/devices/{gw}/flyto` (JWT atau `X-API-Key`).
2. `main.py`: cek peran (`need("pilot")`) → cek kunci kendali (`check_flight_lock`) → cek batas (`validate_target`).
3. `run()` → `bridge.call()` mengirim `{"tid","bid","method":"fly_to_point","data":…}` ke topic `thing/product/{gw}/services`, lalu menunggu `services_reply` dengan `tid` yang sama (maks 8 detik).
4. Hasil dicatat di audit, dikembalikan ke klien: `{ok, result, result_text, tid, timeout, reply}`.
5. Progres terbang datang sebagai event `fly_to_point_progress` di topic `events`, diteruskan ke WebSocket sebagai `{"type":"progress"}`.

## Topic MQTT Autel Cloud API
| Arah | Topic | Isi |
|---|---|---|
| naik | `thing/product/{sn}/osd`, `/state` | telemetri, perubahan status |
| turun / naik | `thing/product/{gw}/services` / `services_reply` | perintah dan balasannya |
| naik / turun | `thing/product/{gw}/events` / `events_reply` | progres, HMS, upload media |
| naik / turun | `thing/product/{gw}/requests` / `requests_reply` | permintaan dari remote (mis. kredensial upload) |
| turun | `thing/product/{gw}/property/set` | ubah properti |
| naik / turun | `sys/product/{gw}/status` / `status_reply` | online/offline, topologi |
| turun / naik | `thing/product/{gw}/drc/down` / `drc/up` | joystick DRC 10 Hz + heartbeat |

## Keputusan desain
- **Bridge tanpa UI.** Semua UI (dashboard lapangan, command center) adalah klien API. Bridge bisa dipasang on-prem tanpa mengubah UI.
- **Satu remote = satu drone** (batasan Autel). Multi-drone = beberapa remote, masing-masing gateway.
- **Rute multi-titik** dibuat di server (fly_to_point berurutan) karena `fly_to_point` hanya menerima satu titik. Untuk rute panjang/terencana pakai misi WPML.
- **Kunci kendali per gateway**: hanya satu operator yang memegang kendali terbang; STOP/RTH/emergency selalu boleh.
- **SQLite** cukup untuk skala satu lokasi; ganti ke PostgreSQL bila banyak lokasi/HA.
