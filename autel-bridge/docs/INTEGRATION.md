# Panduan Integrasi Command Center – API v1

Dokumen ini untuk tim/vendor sistem command center yang akan menghubungkan sistemnya ke **Autel Bridge**. Referensi interaktif lengkap (semua endpoint, skema, dan bisa dicoba langsung) ada di:

- Swagger UI: `http://<SERVER>:8000/api/docs`
- OpenAPI JSON: `http://<SERVER>:8000/api/openapi.json` (bisa di-generate menjadi SDK klien)

## 0. Cek koneksi
`GET /api/v1/health` (tanpa autentikasi) → `{"status":"ok","broker_connected":true,"devices_online":1}`.

**Contoh referensi lengkap:** Field Dashboard (`field-dashboard/web/app.js`) memakai semua endpoint di dokumen ini.

## 1. Autentikasi
Admin bridge membuat **API key** lewat halaman admin Field Dashboard atau `POST /api/v1/api-keys`. Key hanya ditampilkan sekali.

| Peran key | Hak |
|---|---|
| `viewer` | Membaca status, telemetri, video, media, peringatan |
| `pilot` | + memerintah drone (terbang, kamera, live, DRC, misi) |
| `admin` | + perintah mentah, audit, pengguna |

Kirim di setiap request:
```
X-API-Key: acc_xxxxxxxxxxxxxxxxx
```
Alternatif untuk aplikasi berbasis login pengguna: `POST /api/v1/auth/login`, lalu header `Authorization: Bearer <token>`.

Semua perintah tercatat di audit log dengan pelaku `apikey:<nama key>`.

## 2. Model data
- **Gateway** = remote controller, diidentifikasi dengan SN remote (mis. `TH7923501080`). Semua perintah dialamatkan ke gateway.
- **Drone** = sub-device yang terhubung ke gateway (`drone_sn`).
- Koordinat WGS84 (derajat). Ketinggian perintah = meter **relatif titik takeoff**.

## 3. Endpoint utama

### Status & telemetri
| Method | Path | Keterangan |
|---|---|---|
| GET | `/api/v1/devices` | Daftar remote + ringkasan (online, posisi, baterai, kendali, live, tugas) |
| GET | `/api/v1/devices/{gw}` | Satu perangkat |
| GET | `/api/v1/devices/{gw}/telemetry` | Telemetri mentah lengkap (OSD drone & remote) |
| GET | `/api/v1/telemetry.geojson` | Semua drone sebagai GeoJSON FeatureCollection (untuk GIS) |
| GET | `/api/v1/system` | Status broker, batas keamanan, URL dasar video |

### Kendali terbang
Body perintah terbang: `{"lat": -6.9146, "lon": 107.6099, "height": 30, "speed": 5}`.

| Method | Path | Keterangan |
|---|---|---|
| POST | `/api/v1/devices/{gw}/authority/flight` | Ambil kendali terbang (wajib sebelum takeoff/flyto/DRC/misi) |
| POST | `/api/v1/devices/{gw}/authority/release` | Lepas kunci kendali di server |
| POST | `/api/v1/devices/{gw}/takeoff` | Takeoff otomatis ke titik |
| POST | `/api/v1/devices/{gw}/flyto` | Terbang ke titik (drone sudah di udara) |
| POST | `/api/v1/devices/{gw}/flyto/stop` | STOP: hover di tempat |
| POST | `/api/v1/devices/{gw}/rth` | Pulang dan mendarat |
| POST | `/api/v1/devices/{gw}/rth/cancel` | Batalkan RTH |

**Kunci kendali.** Hanya satu pelaku (pengguna atau API key) yang memegang kendali terbang per drone. Pelaku lain akan menerima `409` dan bisa mengirim `"takeover": true` untuk mengambil alih secara sadar. Perintah keselamatan (STOP, RTH, berhenti darurat DRC) **selalu diterima** dari pilot mana pun.

**Batas keamanan.** Server menolak perintah (`400`) yang melewati batas tinggi, jarak dari posisi drone, atau kecepatan yang diatur di `.env`.

### Kamera & gimbal
| Method | Path | Body |
|---|---|---|
| POST | `/api/v1/devices/{gw}/authority/payload` | `{}` (payload_index otomatis) |
| POST | `/api/v1/devices/{gw}/camera/photo` | `{}` |
| POST | `/api/v1/devices/{gw}/camera/record/start` / `stop` | `{}` |
| POST | `/api/v1/devices/{gw}/camera/zoom` | `{"factor": 10, "camera_type": "zoom"}` |
| POST | `/api/v1/devices/{gw}/camera/zoom/continuous` | `{"action": "in"}` lalu `{"action": "stop"}` |
| POST | `/api/v1/devices/{gw}/gimbal/move` | `{"pitch_speed": 15}` lalu `{"pitch_speed": 0}` |
| POST | `/api/v1/devices/{gw}/gimbal/reset` | `{"mode": "center"}` (`center`/`down`/`yaw_center`/`down45`) |
| POST | `/api/v1/devices/{gw}/camera/look-at` | `{"lat": .., "lon": .., "height": 2}` |
| POST | `/api/v1/devices/{gw}/camera/mode` | `{"mode": "photo"}` atau `"video"` |
| POST | `/api/v1/devices/{gw}/camera/storage/photo` / `video` | `{"lenses": ["wide","zoom","ir"]}`: lensa yang disimpan |
| POST | `/api/v1/devices/{gw}/speaker/volume` | `{"volume": 60}` (bila speaker terpasang) |

### AI target recognition
| Method | Path | Keterangan |
|---|---|---|
| POST | `/api/v1/devices/{gw}/ai/start` | `{"lens": "visible"}` atau `"ir"`, opsional `"target_types": [..]` |
| POST | `/api/v1/devices/{gw}/ai/stop` | |
| GET | `/api/v1/devices/{gw}/ai/detections` | Hasil terakhir: `objs[]` berisi `cls_id`, `tracker_id`, `bbox` (proporsi layar), `pos` (lat/lng target) |

Hasil deteksi juga dikirim real-time lewat WebSocket `type: detection`.

### Video
| Method | Path | Keterangan |
|---|---|---|
| POST | `/api/v1/devices/{gw}/live/start` | `{"lens": "zoom", "quality": 3}`. Response berisi `urls` |
| POST | `/api/v1/devices/{gw}/live/stop` | |
| POST | `/api/v1/devices/{gw}/live/lens` | `{"lens": "ir"}` (`normal`/`wide`/`zoom`/`ir`) |
| POST | `/api/v1/devices/{gw}/live/quality` | `{"quality": 2}` (2 = 720p, 3 = 1080p) |
| GET | `/api/v1/devices/{gw}/live` | Status + URL |

Format `urls` yang dikembalikan:
```json
{"rtsp": "rtsp://SERVER:8554/live/<drone_sn>",
 "hls": "http://SERVER:8888/live/<drone_sn>/index.m3u8",
 "webrtc_whep": "http://SERVER:8889/live/<drone_sn>/whep",
 "webrtc_player": "http://SERVER:8889/live/<drone_sn>"}
```
- **VMS / video wall / NVR**: pakai `rtsp`.
- **Web**: pakai `webrtc_whep` (latensi rendah) atau `hls`.

### Joystick real-time (DRC)
1. `POST /devices/{gw}/authority/flight`
2. `POST /devices/{gw}/drc/enter`
3. Kirim stik **≥ 5×/detik** selama digerakkan:
   - lewat WebSocket: `{"type":"drc_stick","gateway":"<gw>","x":2,"y":0,"h":0,"w":0}`, atau
   - lewat REST: `POST /devices/{gw}/drc/stick`

   `x` maju/mundur, `y` kanan/kiri (m/s), `h` naik/turun (m/s), `w` putar (°/s).
   Kalau stik tidak dikirim selama 0,4 detik, server otomatis mengirim 0 dan drone hover.
4. `POST /devices/{gw}/drc/exit`. Berhenti darurat: `POST /devices/{gw}/drc/emergency-stop`.

### Rute multi-titik (drone sudah di udara)
Perintah `flyto` Autel hanya menerima 1 titik. Endpoint rute membuat bridge menerbangkan drone **titik demi titik**: kirim flyto, tunggu sampai, jalankan aksi di titik, lalu titik berikutnya. Bisa juga diawali takeoff otomatis.

| Method | Path | Keterangan |
|---|---|---|
| POST | `/api/v1/devices/{gw}/route` | Mulai rute (body di bawah) |
| GET | `/api/v1/devices/{gw}/route` | Status: `running` / `paused` / `done` / `failed` / `stopped`, titik ke berapa |
| POST | `/api/v1/devices/{gw}/route/pause` / `resume` / `stop` | Jeda (drone hover) / lanjut (mengulang titik yang sedang dituju) / hentikan |
| GET/POST/PUT/DELETE | `/api/v1/routes[/{id}]` | Rute tersimpan |
| POST | `/api/v1/devices/{gw}/routes/{id}/start` | Jalankan rute tersimpan (`{"takeoff_first": false}`) |

```json
{"name": "Patroli pagar", "speed": 6, "takeoff_first": false, "finish": "loop", "loops": 0,
 "points": [
   {"lat": -6.9146, "lon": 107.6099, "height": 40},
   {"lat": -6.9150, "lon": 107.6105, "height": 40, "hover_s": 5, "photo": true},
   {"lat": -6.9155, "lon": 107.6100, "height": 45, "record": "start"}]}
```
- `finish`: `hover` (diam di titik terakhir), `rth` (pulang), atau `loop` (ulang; `loops: 0` = terus sampai dihentikan).
- Aksi per titik: `hover_s`, `photo`, `record: start|stop`. Kecepatan bisa diatur per titik.
- STOP, RTH, berhenti darurat, masuk DRC, atau perintah takeoff/flyto manual **otomatis menghentikan rute**.
- Kalau drone tidak sampai dalam batas waktu wajar, atau perintah ditolak, rute berhenti dengan status `failed` dan drone diperintah hover.

**Rute vs misi waypoint.** Rute dijalankan oleh server dan bisa dimulai saat drone sudah di udara. Cocok untuk patroli dinamis dari command center. Misi waypoint (di bawah) dikirim sebagai file ke drone, dimulai dari darat, dan tetap berjalan walaupun koneksi ke server putus.

### Misi waypoint
| Method | Path | Keterangan |
|---|---|---|
| GET/POST | `/api/v1/missions` | Daftar / buat misi |
| GET/PUT/DELETE | `/api/v1/missions/{id}` | |
| GET | `/api/v1/missions/{id}/kmz` | Unduh file WPML |
| POST | `/api/v1/devices/{gw}/missions/{id}/execute` | Kirim dan jalankan (drone di darat). Response berisi `flight_id` |
| POST | `/api/v1/devices/{gw}/mission/pause` / `resume` / `cancel` | |
| GET | `/api/v1/mission-runs` | Riwayat dan status eksekusi |

Contoh body misi:
```json
{"name": "Patroli Gerbang",
 "waypoints": [
   {"lat": -6.9146, "lon": 107.6099, "height": 40, "gimbal_pitch": -45, "photo": true},
   {"lat": -6.9150, "lon": 107.6105, "height": 40, "hover_s": 5, "record": "start"},
   {"lat": -6.9155, "lon": 107.6100, "height": 40, "record": "stop"}],
 "settings": {"speed": 6, "finish_action": "goHome", "rth_altitude": 60}}
```

### Marker bersama (map elements)
Marker yang dibuat command center muncul di peta app pilot, dan marker yang dibuat pilot di app muncul di command center.

| Method | Path | Body / keterangan |
|---|---|---|
| GET | `/api/v1/map/groups` | Semua grup + elemen. Grup `Pilot (app shared)` berisi marker dari pilot |
| POST | `/api/v1/map/elements` | `{"name": "Target A", "lat": .., "lon": .., "color": "#E23C39", "obj_type": 2}` atau `"geometry"` GeoJSON (Point/LineString/Polygon) |
| PUT | `/api/v1/map/elements/{id}` | Ubah nama/posisi |
| DELETE | `/api/v1/map/elements/{id}` | |

Perubahan dikirim lewat WebSocket `type: map_element` (`action`: create/update/delete).

### Properti perangkat
`POST /api/v1/devices/{gw}/properties` dengan `{"properties": {...}}` untuk properti yang bisa ditulis (accessMode `rw`) sesuai dokumentasi Device Attributes Autel.

### Media, peringatan, audit
| Method | Path |
|---|---|
| GET | `/api/v1/media?gateway=&flight_id=` |
| GET | `/api/v1/media/{id}/url`: URL unduhan sementara (1 jam) |
| GET | `/api/v1/alerts?active=true` |
| GET | `/api/v1/audit` (admin) |

### Format respons perintah
```json
{"ok": true, "method": "fly_to_point", "tid": "…", "result": 0, "timeout": false, "reply": {"result": 0}, "result_text": null}
```
Contoh ditolak:
```json
{"ok": false, "method": "fly_to_point", "result": 319022, "result_text": "Point flight execution failed", ...}
```
- `result` = kode dari drone (0 = sukses). `result_text` = penjelasan kode dari tabel Error Codes resmi Autel (±325 kode, sudah dibundel di bridge). Kode yang tidak ada di tabel → `"Unknown error code N"`.
- Kamus lengkap: `GET /api/v1/errors`, satu kode: `GET /api/v1/errors?code=319022`.
- Event `progress` di WebSocket yang membawa `result` ≠ 0 juga diberi `result_text`. Pesan kegagalan rute dan status `mission_runs` ikut memuat teksnya.
- `timeout: true` berarti remote tidak membalas dalam 8 detik.
- Kode HTTP: `400` input/batas, `401` autentikasi, `403` peran, `404` perangkat tidak dikenal, `409` kendali dipegang pihak lain atau syarat belum terpenuhi, `503` broker terputus.

## 4. WebSocket (kejadian real-time)
```
ws://SERVER:8000/api/v1/ws?api_key=acc_xxx
```
Pesan pertama `{"type":"snapshot", ...}`, lalu aliran pesan:

| `type` | Isi |
|---|---|
| `telemetry` | `sn`, `gateway`, `data` (OSD mentah), `t` |
| `device` | remote online / perubahan drone terhubung |
| `progress` | progres takeoff/flyto/misi (`method`, `data`) |
| `alert` / `alert_cleared` | peringatan HMS baru / teratasi (`text`, `level`, `code`) |
| `live` | sesi video mulai/berhenti (dengan `urls`) |
| `controller` | perubahan pemegang kendali |
| `drc` | status DRC, latensi, penolakan |
| `media` | file baru ter-upload |
| `detection` | hasil AI target recognition (`data.objs[]`) |
| `route` | status rute multi-titik (`route.status`, `route.index`, `route.message`) |
| `map_element` | marker dibuat/diubah/dihapus (`action`, `element`) |
| `reply`, `event`, `log` | balasan/kejadian lain dan log pesan (`log` hanya untuk peran pilot ke atas) |

Klien boleh mengirim `{"type":"ping"}` (dibalas `pong`) dan `drc_stick`.

## 5. Endpoint untuk app pilot (eksperimental)
Bridge juga menyediakan endpoint yang dipanggil **app di remote**, mengikuti dokumentasi Autel untuk Map Elements dan Situational Awareness: `POST /manage/api/v1/login`, `GET /manage/api/v1/workspaces/default/devices/topologies`, `/map/api/v1/workspaces/default/element-groups...`, dan WebSocket `/api/v1/ws?x-auth-token=...`. Di WebSocket ini bridge mendorong posisi semua drone (`device_osd`) dan perubahan marker ke setiap pilot. Command center **tidak perlu** memanggil endpoint ini. Cara app remote dikonfigurasi untuk memakainya masih perlu diverifikasi di unit asli.

## 6. Contoh cepat
```bash
S=http://SERVER:8000; K="X-API-Key: acc_xxx"
curl -s -H "$K" $S/api/v1/devices
curl -s -H "$K" -X POST $S/api/v1/devices/TH7923501080/live/start -H 'Content-Type: application/json' -d '{"lens":"zoom"}'
curl -s -H "$K" -X POST $S/api/v1/devices/TH7923501080/authority/flight -H 'Content-Type: application/json' -d '{}'
curl -s -H "$K" -X POST $S/api/v1/devices/TH7923501080/flyto -H 'Content-Type: application/json' \
     -d '{"lat":-6.9146,"lon":107.6099,"height":40,"speed":6}'
```

```python
import json, requests, websocket  # pip install requests websocket-client
S, KEY, GW = "http://SERVER:8000", "acc_xxx", "TH7923501080"
H = {"X-API-Key": KEY}
print(requests.get(f"{S}/api/v1/devices", headers=H).json())
ws = websocket.create_connection(f"ws://SERVER:8000/api/v1/ws?api_key={KEY}")
while True:
    m = json.loads(ws.recv())
    if m["type"] == "telemetry" and m.get("gateway") == GW:
        d = m["data"]; print(d.get("latitude"), d.get("longitude"), d.get("elevation"))
```

## 7. Pola integrasi yang disarankan
- **Peta situasi**: langganan WebSocket `telemetry`, atau polling `telemetry.geojson` tiap 1–2 detik.
- **Video wall**: panggil `live/start`, lalu tambahkan URL `rtsp` sebagai kamera di VMS.
- **Patroli dari peta**: operator menggambar beberapa titik, lalu `POST /route` dengan `finish: loop`. Status dipantau dari WebSocket `route`.
- **Perintah dari peta**: operator klik titik, lalu `authority/flight` (sekali), lalu `flyto`. Sediakan tombol STOP dan RTH yang selalu terlihat.
- **Alarm**: teruskan `alert` dengan `level` 2 ke sistem alarm command center.
- **Keamanan**: gunakan key `viewer` untuk sistem yang hanya memantau. Key `pilot` hanya untuk konsol operator.


## Lampiran: cakupan Autel Enterprise Cloud API
| Modul Autel | Method / fitur | Endpoint bridge |
|---|---|---|
| Device management | `update_topo`, `status_reply`, OSD/state | otomatis + `/devices`, `/telemetry` |
| Livestream | `live_start_push`, `live_stop_push`, `live_set_quality`, `live_lens_change` | `/live/*` |
| Media | `storage_config_get`, `file_upload_callback` | otomatis + `/media` |
| Wayline | `flighttask_prepare/execute/pause/recovery/undo`, `flighttask_progress`, `return_home`, `return_home_cancel` | `/missions/*`, `/mission/*`, `/rth` |
| HMS | `hms` | otomatis + `/alerts` |
| Command flight | `flight_authority_grab`, `payload_authority_grab`, `takeoff_to_point`, `fly_to_point`, `fly_to_point_stop`, progres | `/authority/*`, `/takeoff`, `/flyto`, `/route` |
| DRC | `drc_mode_enter/exit`, `drone_control`, `drone_emergency_stop`, `heart_beat`, `hsi_info_push`, `joystick_invalid_notify` | `/drc/*` + WebSocket |
| Payload | `camera_photo_take`, `camera_recording_start/stop`, `camera_mode_switch`, `camera_focal_length_set/drag`, `camera_screen_drag`, `camera_look_at`, `gimbal_reset`, `photo_storage_set`, `video_storage_set`, `speaker_play_volume_set` | `/camera/*`, `/gimbal/*`, `/speaker/*` |
| Target recognition | `target_detect_open/close`, `target_detect_result_report` | `/ai/*` + WebSocket |
| Properti | `property/set` | `/properties` |
| Map elements | HTTP create/get/update/delete + push WebSocket | `/map/*` + endpoint app pilot |
| Situational awareness | topologi + push `device_osd`/`device_update_topo` | endpoint app pilot |
