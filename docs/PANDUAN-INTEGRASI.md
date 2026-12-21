# Dokumen Integrasi Autel Bridge

Penulis: **tpz22rc** · Versi Bridge API 0.1.0 · 21 Desember 2026

## Ringkasan

Autel Bridge adalah **penghubung (gateway) antara drone Autel EVO Max 4T dan sistem command center**. Bridge menerjemahkan Autel Cloud API, protokol khusus Autel berbasis MQTT, menjadi API standar: REST, WebSocket, dan stream video. Sistem command center cukup memanggil API HTTP biasa tanpa perlu memahami protokol Autel.

**Integrasi berarti sistem command center memakai drone lewat Bridge API.** Wujud teknisnya ada empat:

1. **Membaca data drone:** posisi, ketinggian, baterai, status, peringatan, untuk ditampilkan di peta dan layar command center.
2. **Mengirim perintah:** terbang ke titik, jalankan misi, pulang, STOP, foto, zoom.
3. **Menampilkan video live:** dari alamat video yang diberikan bridge, di layar atau di VMS command center.
4. **Mengambil media:** foto dan video hasil terbang.

Bridge dibuat **tanpa tampilan (API-only)**, sehingga dashboard bisa dibangun oleh tim command center, oleh SRND, atau keduanya. Versi yang dijelaskan di dokumen ini: Bridge API 0.1.0.

## Arsitektur dan cara kerja

Drone tidak terhubung langsung ke server. Drone terhubung ke remote controller lewat radio; modul Cloud Service di aplikasi UAV pada remote lalu mengirim data ke server lewat internet, VPN, atau 4G. Paket Autel Bridge berjalan di server itu dan membuka API untuk command center.

```mermaid
flowchart LR
  D["Drone<br/>EVO Max 4T"] <-- radio --> RC["Remote<br/>app UAV (Cloud Service)"]
  subgraph S["Server (on-prem / cloud)"]
    MQ["MQTT broker<br/>port 1883"]
    MD["Penyimpanan media<br/>S3 · port 9000"]
    VS["Server video<br/>RTMP 1935"]
    BR["Bridge API<br/>port 8000"]
    MQ <--> BR
    MD --> BR
  end
  RC <-- "MQTT (internet / 4G)" --> MQ
  RC -- upload --> MD
  RC -- RTMP --> VS
  BR <-- "REST + WebSocket" --> CC["Command center"]
  BR <-- "REST + WebSocket" --> FD["Dashboard lapangan (SRND)"]
  VS -- "RTSP / WebRTC / HLS" --> CC
  VS -- "WebRTC / HLS" --> FD
```

Server (on-prem / cloud)\
Drone · EVO Max 4T\
radio\
Remote · app UAV\
via internet / 4G\
MQTT broker · port 1883\
Penyimpanan · media · S3 9000\
Server video · RTMP 1935\
Bridge · API · port 8000\
REST + WebSocket\
Command · center\
REST + WebSocket\
Dashboard · lapangan (SRND)\
video live: RTSP · WebRTC · HLS

Perintah dan telemetri lewat Bridge API; video live diambil langsung dari server video memakai alamat yang diberikan bridge.

Paket Autel Bridge terdiri dari empat layanan yang berjalan bersama di Docker pada satu server:

| Layanan | Port | Fungsi | Siapa yang terhubung |
| --- | --- | --- | --- |
| **Bridge API** | 8000 | Otak sistem: menerima perintah, meneruskannya ke drone, mengatur login, kunci kendali, batas terbang, audit, misi, rute | Command center, dashboard lapangan |
| MQTT broker | 1883 | Pengantar pesan antara remote dan Bridge API; tidak memahami isi pesan | Remote, Bridge API |
| Server video | 1935 masuk; 8554, 8888, 8889 keluar | Menerima video drone (RTMP) dan menyajikannya sebagai RTSP, HLS, WebRTC | Remote, penonton video |
| Penyimpanan media (S3) | 9000 | Menyimpan foto dan video yang diupload drone | Remote, pengunduh media |

Data yang mengalir:

| Jenis data | Dari remote ke server | Dari server ke command center |
| --- | --- | --- |
| Telemetri (posisi, ketinggian, baterai, status) | MQTT, ±1 kali per detik | REST, WebSocket real-time, GeoJSON |
| Perintah | – | REST, diteruskan bridge ke remote lewat MQTT |
| Video live | RTMP ke server video | RTSP, HLS, WebRTC |
| Foto dan video rekaman | Upload ke penyimpanan S3 | REST (daftar dan link unduh) |
| Event (progres, peringatan kesehatan, deteksi AI) | MQTT | WebSocket dan REST |

Tim command center hanya berhubungan dengan **Bridge API** dan alamat video yang diberikannya. MQTT broker dan penyimpanan media dikelola SRND.

## Peran client dan server

**Paket Autel Bridge adalah server; remote, command center, dan dashboard lapangan adalah client.** Client adalah pihak yang memulai koneksi; server adalah pihak yang menunggu dihubungi.

| Koneksi | Client | Server |
| --- | --- | --- |
| Remote → MQTT broker | Remote (Cloud Service di app UAV) | MQTT broker |
| Remote → server video | Remote (mengirim video RTMP) | Server video |
| Remote → penyimpanan media | Remote (upload foto/video) | Penyimpanan media |
| Bridge API → MQTT broker | Bridge API | MQTT broker |
| Command center → Bridge API | Command center | Bridge API |
| Dashboard lapangan → Bridge API | Dashboard lapangan | Bridge API |
| Command center → server video | Command center (menonton) | Server video |

Konsekuensinya:

- **Remote yang menghubungi server.** Remote di lapangan harus bisa menjangkau alamat server; server tidak perlu menjangkau remote.
- **Command center yang menghubungi bridge.** Jaringan command center harus bisa menjangkau port 8000 dan port video; bridge tidak perlu menjangkau command center.
- **Bridge API berperan ganda:** server bagi command center dan client bagi MQTT broker. Itu yang membuatnya menjadi jembatan.
- Lewat WebSocket bridge mendorong data tanpa diminta, tetapi koneksinya tetap dibuka oleh command center, jadi perannya tidak berubah.

## Cloud API Autel dan Bridge API

**Cloud API adalah bahasa yang ditetapkan Autel; Bridge API mengimplementasikan bahasa itu di sisi server dan menyajikannya sebagai REST.** Command center tidak perlu mempelajari Cloud API.

| Sisi | Pelaksana Cloud API | Dibuat oleh |
| --- | --- | --- |
| Drone | Modul Cloud Service di aplikasi UAV pada remote | Autel |
| Pengantar pesan | MQTT broker (Mosquitto) | Software jadi |
| Server | Bridge API | SRND |

Perbedaan MQTT broker dan Bridge API:

|  | MQTT broker | Bridge API |
| --- | --- | --- |
| Fungsi | Meneruskan pesan | Mengolah dan mengendalikan |
| Memahami isi pesan | Tidak | Ya |
| Protokol ke luar | MQTT | REST dan WebSocket |
| Pemeriksaan keamanan | Hanya username/password koneksi | Peran, kunci kendali, batas terbang, audit |

Contoh pemetaan fungsi:

| Fungsi Cloud API (MQTT) | Endpoint Bridge API (REST) |
| --- | --- |
| `flight_authority_grab` | `POST /api/v1/devices/{gw}/authority/flight` |
| `takeoff_to_point` | `POST /api/v1/devices/{gw}/takeoff` |
| `fly_to_point` / `fly_to_point_stop` | `POST /api/v1/devices/{gw}/flyto` / `flyto/stop` |
| `return_home` | `POST /api/v1/devices/{gw}/rth` |
| `camera_photo_take`, `camera_focal_length_set` | `POST /api/v1/devices/{gw}/camera/photo`, `camera/zoom` |
| `live_start_push`, `live_lens_change` | `POST /api/v1/devices/{gw}/live/start`, `live/lens` |
| `drc_mode_enter` + `drone_control` | `POST /api/v1/devices/{gw}/drc/enter` + stik lewat WebSocket |
| `flighttask_prepare` + `flighttask_execute` | `POST /api/v1/devices/{gw}/missions/{id}/execute` |
| Topik `osd` / `state` | `GET /api/v1/devices/{gw}/telemetry`, WebSocket, GeoJSON |

Hubungannya tidak selalu satu banding satu:

- **Digabung:** menjalankan misi di Cloud API butuh beberapa langkah (buat file misi, hitung MD5, prepare, execute); di bridge cukup satu panggilan.
- **Ditambah:** rute multi-titik, login dan peran, kunci kendali, batas terbang, audit log, penjelasan kode error. Semua ini tidak ada di Cloud API.
- **Tidak berlaku:** fungsi Dock/Nest dan koneksi 4G langsung ke drone. Itu jenis integrasi lain, tidak dipakai di setup remote.
- **Belum dibungkus:** upgrade firmware jarak jauh dan pengambilan log perangkat; bisa dikirim lewat endpoint `raw` (admin) atau dibuatkan endpoint bila dibutuhkan.

## Dasar HTTP untuk membaca daftar API

**GET, POST, PUT, PATCH, dan DELETE adalah jenis permintaan yang dikirim client ke server; server hanya menjawab.** Setiap baris di daftar API dibaca sebagai: command center mengirim jenis permintaan ini ke alamat ini, lalu bridge menjawab.

| Jenis | Artinya | Contoh di Bridge API |
| --- | --- | --- |
| **GET** | Membaca data, tidak mengubah apa pun | `GET /api/v1/devices`: drone apa saja yang online |
| **POST** | Menyuruh atau membuat sesuatu | `POST /api/v1/devices/{gw}/rth`: drone pulang; `POST /api/v1/missions`: buat misi |
| **PUT** | Mengganti isi data yang sudah ada | `PUT /api/v1/missions/{id}`: ubah misi tersimpan |
| **PATCH** | Mengubah sebagian data | `PATCH /api/v1/users/{id}`: ganti peran pengguna |
| **DELETE** | Menghapus data | `DELETE /api/v1/routes/{id}`: hapus rute tersimpan |

Cara membaca alamat:

- `/api/v1/devices/{gw}/flyto`: bagian dalam kurung kurawal diganti nilai nyata. `{gw}` = nomor seri remote; `{id}` = nomor data dari hasil GET sebelumnya.
- POST, PUT, dan PATCH biasanya membawa data JSON, misalnya `{"lat": -6.9147, "lon": 107.6098, "height": 30}`.
- GET aman: drone tidak akan bergerak. POST di modul kendali terbang menggerakkan drone, karena itu butuh peran pilot.

Kode status jawaban:

| Kode | Arti |
| --- | --- |
| `200` | Berhasil diproses bridge (lihat juga `ok` di isi jawaban) |
| `400` | Permintaan ditolak bridge, misalnya target di luar batas terbang |
| `401` | Belum login atau API key salah |
| `403` | Peran tidak cukup, misalnya viewer mencoba memerintah |
| `404` | Perangkat atau data tidak ditemukan |
| `409` | Bentrok: kendali dipegang operator lain, atau drone belum punya GPS |
| `422` | Format data salah atau kurang |

## Cara berkomunikasi

**REST untuk perintah dan data sesekali, WebSocket untuk data real-time, protokol streaming untuk video.** Ketiganya memakai API key yang sama.

| Kebutuhan | Jalur | Pola |
| --- | --- | --- |
| Menyuruh drone, mengambil data sesekali | REST (HTTP) di port 8000 | Tanya-jawab: command center bertanya, bridge menjawab |
| Peta, status, progres, peringatan | WebSocket di port 8000 | Satu koneksi tetap terbuka; bridge mendorong data begitu ada |
| Video live | RTSP 8554, WebRTC 8889, HLS 8888 | Command center memutar langsung dari server video |

Alamat dasar:

- REST: `http://<alamat-server>:8000/api/v1/...`
- WebSocket: `ws://<alamat-server>:8000/api/v1/ws?api_key=<API key>`
- Dokumentasi interaktif (Swagger): `http://<alamat-server>:8000/api/docs`

Format data:

| Data | Format |
| --- | --- |
| Koordinat | WGS84, derajat desimal (`lat`, `lon`) |
| Ketinggian | Meter, relatif terhadap titik takeoff |
| Kecepatan | m/s |
| Waktu | Unix timestamp (detik) |
| Isi permintaan dan jawaban | JSON, UTF-8 |
| Identitas perangkat | `{gw}` = nomor seri remote; nomor seri drone ada di data perangkat |

## Autentikasi, peran, dan format respons

**Sistem command center memakai API key; pengguna manusia memakai login yang menghasilkan token.**

| Cara | Dipakai oleh | Cara mengirim |
| --- | --- | --- |
| API key | Sistem lain (command center, layanan backend) | Header `X-API-Key: acc_xxxxx`, atau `?api_key=` di WebSocket |
| Token login | Pengguna dashboard | `POST /api/v1/auth/login`, lalu header `Authorization: Bearer <token>` atau `?token=` di WebSocket |

API key dibuat admin bridge, ditampilkan sekali saat dibuat, dan bisa dicabut kapan saja. Setiap API key punya satu peran:

| Peran | Boleh |
| --- | --- |
| **viewer** | Membaca semua data: perangkat, telemetri, video, misi, media, peringatan |
| **pilot** | Semua hak viewer, ditambah memberi perintah ke drone dan mengelola misi, rute, marker |
| **admin** | Semua hak pilot, ditambah mengelola pengguna, API key, melihat audit, perintah `raw` |

Saran: sistem yang hanya memantau memakai key viewer; key pilot hanya untuk konsol operator yang memang memerintah drone.

Setiap perintah ke drone dijawab dengan format yang sama:

```json
{"ok": true,  "method": "fly_to_point", "tid": "…", "result": 0,      "result_text": null,                            "timeout": false}
{"ok": false, "method": "fly_to_point", "tid": "…", "result": 319022, "result_text": "Point flight execution failed", "timeout": false}
```

| Field | Arti |
| --- | --- |
| `ok` | `true` bila drone menerima perintah |
| `method` | Nama fungsi Cloud API yang dikirim ke drone |
| `tid` | Nomor transaksi, untuk menelusuri di log |
| `result` | Kode hasil dari drone; 0 = sukses |
| `result_text` | Penjelasan kode error resmi Autel (325 kode), `null` bila sukses |
| `timeout` | `true` bila remote tidak menjawab dalam 8 detik |

Tampilkan `result_text` ke operator setiap kali `ok` bernilai `false`, supaya operator tahu penyebabnya. Arti kode apa pun bisa dicek lewat `GET /api/v1/errors?code=<kode>`.

## Daftar fungsi API

**Bridge API menyediakan 75 endpoint REST untuk klien dan 1 WebSocket.** Semua alamat diawali `http://<alamat-server>:8000`. Kolom Peran menunjukkan peran minimum; *login* berarti peran apa pun (viewer ke atas).

### Sistem dan perangkat

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Cek kesehatan layanan | `GET /api/v1/health` | tanpa login |
| Login pengguna, mendapat token | `POST /api/v1/auth/login` | tanpa login |
| Info pengguna yang sedang login | `GET /api/v1/auth/me` | login |
| Info sistem (versi, batas terbang, koneksi) | `GET /api/v1/system` | login |
| Daftar remote dan drone | `GET /api/v1/devices` | login |
| Detail satu perangkat | `GET /api/v1/devices/{gw}` | login |
| Telemetri terakhir | `GET /api/v1/devices/{gw}/telemetry` | login |
| Posisi semua drone (GeoJSON) | `GET /api/v1/telemetry.geojson` | login |
| Arti kode error Autel | `GET /api/v1/errors?code=319022` | login |
| Log pesan terakhir (diagnosa) | `GET /api/v1/logs` | pilot |

### Kendali terbang

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Ambil kendali terbang (bisa takeover) | `POST /api/v1/devices/{gw}/authority/flight` | pilot |
| Ambil kendali kamera/payload | `POST /api/v1/devices/{gw}/authority/payload` | pilot |
| Lepas kunci kendali | `POST /api/v1/devices/{gw}/authority/release` | pilot |
| Takeoff lalu terbang ke titik dan hover | `POST /api/v1/devices/{gw}/takeoff` | pilot |
| Terbang ke satu titik | `POST /api/v1/devices/{gw}/flyto` | pilot |
| STOP, drone hover (selalu diizinkan) | `POST /api/v1/devices/{gw}/flyto/stop` | pilot |
| Pulang dan mendarat (selalu diizinkan) | `POST /api/v1/devices/{gw}/rth` | pilot |
| Batalkan pulang | `POST /api/v1/devices/{gw}/rth/cancel` | pilot |

Isi permintaan takeoff dan flyto: `lat`, `lon`, `height` (meter, minimal 2), `speed` (1–15 m/s), `takeover` (opsional).

### Kamera dan gimbal

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Ambil foto | `POST /api/v1/devices/{gw}/camera/photo` | pilot |
| Mulai / stop rekam | `POST /api/v1/devices/{gw}/camera/record/start` · `/stop` | pilot |
| Zoom ke nilai tertentu (2–200×) | `POST /api/v1/devices/{gw}/camera/zoom` | pilot |
| Zoom terus-menerus (masuk/keluar) | `POST /api/v1/devices/{gw}/camera/zoom/continuous` | pilot |
| Ganti mode foto / video | `POST /api/v1/devices/{gw}/camera/mode` | pilot |
| Pilih lensa yang disimpan | `POST /api/v1/devices/{gw}/camera/storage/photo` · `/video` | pilot |
| Gerakkan gimbal | `POST /api/v1/devices/{gw}/gimbal/move` | pilot |
| Reset gimbal | `POST /api/v1/devices/{gw}/gimbal/reset` | pilot |
| Arahkan kamera ke titik di peta | `POST /api/v1/devices/{gw}/camera/look-at` | pilot |
| Volume speaker (aksesori) | `POST /api/v1/devices/{gw}/speaker/volume` | pilot |

### Video live

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Mulai live, mendapat alamat video | `POST /api/v1/devices/{gw}/live/start` | pilot |
| Stop live | `POST /api/v1/devices/{gw}/live/stop` | pilot |
| Ganti lensa (normal, wide, zoom, termal) | `POST /api/v1/devices/{gw}/live/lens` | pilot |
| Ganti kualitas | `POST /api/v1/devices/{gw}/live/quality` | pilot |
| Status dan alamat video | `GET /api/v1/devices/{gw}/live` | login |

### Joystick (DRC)

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Masuk mode joystick (drone harus terbang) | `POST /api/v1/devices/{gw}/drc/enter` | pilot |
| Keluar mode joystick | `POST /api/v1/devices/{gw}/drc/exit` | pilot |
| Kirim nilai stik (atau lewat WebSocket `drc_stick`) | `POST /api/v1/devices/{gw}/drc/stick` | pilot |
| Berhenti darurat (selalu diizinkan) | `POST /api/v1/devices/{gw}/drc/emergency-stop` | pilot |

Nilai stik harus dikirim ulang paling lambat tiap 0,3 detik selama ditahan; bila berhenti, drone otomatis hover.

### Rute multi-titik

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Jalankan rute (daftar titik) | `POST /api/v1/devices/{gw}/route` | pilot |
| Status rute berjalan | `GET /api/v1/devices/{gw}/route` | login |
| Jeda / lanjut / hentikan rute | `POST /api/v1/devices/{gw}/route/pause` · `/resume` · `/stop` | pilot |
| Daftar rute tersimpan | `GET /api/v1/routes` | login |
| Simpan rute | `POST /api/v1/routes` | pilot |
| Ubah / hapus rute tersimpan | `PUT` · `DELETE /api/v1/routes/{id}` | pilot |
| Jalankan rute tersimpan | `POST /api/v1/devices/{gw}/routes/{id}/start` | pilot |

Isi permintaan rute: `points` (tiap titik `lat`, `lon`, `height`, opsional `speed`, `hover_s`, `gimbal_pitch`, `photo`, `record`), `speed`, `takeoff_first`, `finish` (`hover`, `rth`, atau `loop`), `loops` (0 = terus sampai dihentikan).

### Misi waypoint

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Daftar misi | `GET /api/v1/missions` | login |
| Detail misi | `GET /api/v1/missions/{id}` | login |
| Buat misi | `POST /api/v1/missions` | pilot |
| Ubah / hapus misi | `PUT` · `DELETE /api/v1/missions/{id}` | pilot |
| Unduh file misi (.kmz) | `GET /api/v1/missions/{id}/kmz` | login |
| Kirim dan jalankan misi (drone di darat) | `POST /api/v1/devices/{gw}/missions/{id}/execute` | pilot |
| Jeda / lanjut / batalkan misi | `POST /api/v1/devices/{gw}/mission/pause` · `/resume` · `/cancel` | pilot |
| Riwayat dan status eksekusi misi | `GET /api/v1/mission-runs` | login |

### AI, media, peringatan, peta, properti

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Nyalakan / matikan AI deteksi target | `POST /api/v1/devices/{gw}/ai/start` · `/stop` | pilot |
| Hasil deteksi terakhir | `GET /api/v1/devices/{gw}/ai/detections` | login |
| Daftar foto/video hasil terbang | `GET /api/v1/media` | login |
| Unduh media / link sementara (1 jam) | `GET /api/v1/media/{id}/download` · `/url` | login |
| Peringatan kesehatan drone (HMS) | `GET /api/v1/alerts` | login |
| Daftar marker peta | `GET /api/v1/map/groups` | login |
| Buat marker | `POST /api/v1/map/elements` | pilot |
| Ubah / hapus marker | `PUT` · `DELETE /api/v1/map/elements/{id}` | pilot |
| Ubah properti perangkat | `POST /api/v1/devices/{gw}/properties` | pilot |

### Administrasi

| Fungsi | Endpoint | Peran |
| --- | --- | --- |
| Daftar / buat pengguna | `GET` · `POST /api/v1/users` | admin |
| Ubah peran, password, nonaktifkan pengguna | `PATCH /api/v1/users/{id}` | admin |
| Daftar / buat API key | `GET` · `POST /api/v1/api-keys` | admin |
| Cabut API key | `DELETE /api/v1/api-keys/{id}` | admin |
| Audit log | `GET /api/v1/audit` | admin |
| Kirim fungsi Cloud API apa pun (raw) | `POST /api/v1/devices/{gw}/raw` | admin |

Endpoint berawalan `/manage/api/v1/`, `/map/api/v1/`, dan `/files/wayline/` dipakai oleh remote dan aplikasi pilot, bukan oleh command center.

## Pesan WebSocket real-time

**Satu koneksi WebSocket memberi command center semua kejadian secara langsung, tanpa perlu bertanya berulang-ulang.** Alamatnya `ws://<alamat-server>:8000/api/v1/ws?api_key=<API key>`. Setiap pesan berupa JSON dengan field `type`.

| `type` | Isi | Kegunaan di command center |
| --- | --- | --- |
| `snapshot` | Keadaan lengkap saat koneksi dibuka: perangkat, telemetri, live, rute, deteksi | Mengisi layar awal |
| `telemetry` | `sn`, `gateway`, `data` (posisi, ketinggian, kecepatan, baterai), `t`; ±1 kali per detik | Menggerakkan ikon drone di peta |
| `device` | Remote online/offline, drone terhubung/terputus | Status perangkat |
| `state` | Perubahan status perangkat (firmware, pengaturan) | Info perangkat |
| `progress` | Progres takeoff, terbang ke titik, misi; `result_text` bila gagal | Status tugas yang sedang berjalan |
| `route` | Status rute multi-titik: `status`, `index` titik, `message` | Progres patroli |
| `controller` | Siapa memegang kendali terbang dan payload | Menampilkan operator aktif |
| `live` | Live dimulai/dihentikan, beserta alamat video | Memutar atau menutup video |
| `drc` | Status mode joystick, latensi, penolakan | Konsol joystick |
| `alert` / `alert_cleared` | Peringatan kesehatan drone muncul/teratasi: `code`, `level`, `text` | Alarm operator |
| `detection` | Hasil AI: kelas objek, kotak deteksi, koordinat target | Menandai target di peta |
| `media` | File foto/video baru selesai diupload | Galeri media |
| `map_element` | Marker peta dibuat/diubah/dihapus | Sinkron marker |
| `event`, `reply`, `log` | Event mentah, balasan perintah, log pesan (log hanya untuk pilot ke atas) | Diagnosa |

Pesan yang boleh dikirim client: `{"type": "ping"}` (dibalas `pong`, untuk menjaga koneksi) dan `drc_stick` (nilai stik joystick). Bila koneksi putus, client sebaiknya menyambung ulang otomatis; pesan `snapshot` berikutnya memulihkan keadaan lengkap.

## Video live

**Command center meminta bridge memulai live, lalu memutar video langsung dari server video memakai alamat yang dikembalikan bridge.** Video tidak lewat Bridge API, sehingga tidak membebani API.

Alurnya:

1. `POST /api/v1/devices/{gw}/live/start` dengan isi `{"lens": "zoom", "quality": 3}`. Lensa: `normal`, `wide`, `zoom`, `ir` (termal).
2. Remote mengirim video drone ke server video (RTMP).
3. Jawaban bridge berisi `urls` dengan alamat untuk tiap protokol. Alamat yang sama bisa diambil kapan saja lewat `GET /api/v1/devices/{gw}/live`.
4. Command center memutar salah satu alamat itu.
5. Selesai: `POST /api/v1/devices/{gw}/live/stop`.

| Protokol | Bentuk alamat | Cocok untuk | Jeda |
| --- | --- | --- | --- |
| RTSP | `rtsp://<alamat-server>:8554/live/<SN-drone>` | VMS/NVR, VLC, aplikasi desktop | Rendah |
| WebRTC | `http://<alamat-server>:8889/live/<SN-drone>` | Browser, layar operator | Paling rendah |
| HLS | `http://<alamat-server>:8888/live/<SN-drone>/index.m3u8` | Browser, layar besar | Beberapa detik |

Ganti lensa atau kualitas saat live: `POST .../live/lens` dan `POST .../live/quality`. Saat ini satu drone membawa satu stream live; rekaman video otomatis di server belum disediakan.

## Kemampuan dan status pembuktian

**Bridge mencakup semua modul Autel Cloud API yang berlaku untuk drone dengan remote; yang sudah terbukti di drone asli baru koneksi dan telemetri, modul terbang sedang diuji lapangan.**

| Modul | Yang bisa dilakukan | Status |
| --- | --- | --- |
| Koneksi dan telemetri | Daftar drone online, posisi, ketinggian, kecepatan, baterai, GPS | Terbukti di drone asli |
| Kendali terbang | Ambil kendali, takeoff ke titik, terbang ke titik, STOP, pulang (RTH) | Perlu uji lapangan |
| Kamera dan gimbal | Foto, rekam, zoom, arahkan gimbal, arahkan kamera ke titik di peta | Terbukti di aplikasi uji awal |
| Live video | Mulai/stop, ganti lensa (wide, zoom, termal), ganti kualitas | Terbukti di aplikasi uji awal |
| Joystick (DRC) | Kendali manual dari server dengan keyboard atau gamepad | Perlu uji lapangan |
| Rute multi-titik | Terbang berurutan ke banyak titik, aksi per titik, ulang (loop) | Perlu uji lapangan |
| Misi waypoint | Rencana misi disimpan, dikirim ke drone sebagai file misi, jeda/lanjut/batal | Perlu uji lapangan |
| AI deteksi target | Deteksi orang dan kendaraan dari kamera drone | Perlu uji lapangan |
| Media | Foto/video otomatis terupload ke server | Perlu uji lapangan |
| Peringatan kesehatan (HMS) | Peringatan baterai, sensor, kalibrasi dengan teks penjelasan | Perlu uji lapangan |
| Keamanan dan akses | Login, peran, API key, audit log, batas tinggi/jarak/kecepatan, penjelasan 325 kode error | Siap (tanpa drone) |

Yang belum disediakan dan bisa ditambahkan bila dibutuhkan: login lewat sistem command center (SSO/LDAP), pengiriman data lewat message bus (Kafka/MQTT) ke sistem lain, rekaman video otomatis di server, HTTPS/TLS (dipasang saat instalasi on-prem).

## Keamanan dan keselamatan terbang

**Pengaman berlapis: pilot dengan remote selalu bisa mengambil alih, dan server menolak perintah berbahaya sebelum sampai ke drone.**

| Lapis | Pengaman | Kondisi |
| --- | --- | --- |
| 1. Remote fisik | Pilot menekan Pause/RTH atau menggerakkan stik | Wajib dibuktikan di uji lapangan |
| 2. Tombol darurat | STOP, RTH, dan emergency stop selalu bisa dikirim pilot mana pun, meski kendali dipegang orang lain | Siap |
| 3. Batas di server | Tinggi maks 120 m, jarak maks 1.000 m dari drone, kecepatan maks 12 m/s; bisa diperketat | Siap |
| 4. Kunci kendali | Satu operator memegang kendali terbang; operator lain harus takeover secara eksplisit | Siap |
| 5. Joystick putus | Stik kembali ke nol dalam 0,4 detik bila koneksi putus; drone hover | Siap, perlu uji lapangan |
| 6. Bawaan drone | Hindari rintangan, RTH saat sinyal hilang, RTH baterai lemah | Diatur di aplikasi UAV |

Keamanan akses:

- **Peran** viewer, pilot, admin membatasi siapa boleh membaca, memerintah, atau mengelola.
- **API key per sistem** ditampilkan sekali dan bisa dicabut kapan saja; aktivitasnya tercatat sebagai `apikey:<nama>`.
- **Audit log** mencatat setiap perintah: pengirim, waktu, dan hasil.
- **Password terpisah** untuk admin, remote, jalur joystick, dan penyimpanan media; tidak tersimpan di kode program.

Aturan operasi yang disarankan:

- Pilot lapangan memegang remote selama drone terbang dan menjadi pengambil keputusan terakhir.
- Command center hanya memberi perintah tingkat tinggi (terbang ke titik, misi, pulang, STOP) setelah kesepakatan dengan pilot.
- Tombol STOP dan RTH selalu terlihat di setiap layar yang bisa memerintah drone.

Ditambahkan saat instalasi on-prem: HTTPS/TLS untuk API dan video, serta pembatasan jaringan sehingga port hanya terbuka untuk command center dan jalur remote.

## Kebutuhan infrastruktur dan jaringan

**Satu server Linux kecil cukup untuk satu lokasi; yang paling menentukan adalah jalur jaringan dari remote di lapangan ke server.**

Server:

- Ubuntu 22.04 atau 24.04 dengan akses root; Docker dipasang otomatis oleh script instalasi.
- RAM minimal 1 GB, disarankan 2 GB; CPU 1–2 core.
- Disk sesuai volume foto dan video yang disimpan.
- Bisa on-prem atau cloud; instalasi dengan satu script.

Port yang dibuka:

| Port | Untuk | Diakses oleh |
| --- | --- | --- |
| TCP 1883 | MQTT (koneksi remote) | Remote di lapangan |
| TCP 1935 | Video masuk (RTMP) | Remote di lapangan |
| TCP 9000 | Upload dan unduh foto/video (S3) | Remote, pengunduh media |
| TCP 8000 | Bridge API (REST, WebSocket) | Command center, dashboard lapangan |
| TCP 8554 | Video keluar RTSP | VMS/NVR command center |
| TCP 8888 | Video keluar HLS | Browser |
| TCP 8889 dan UDP 8189 | Video keluar WebRTC | Browser |
| TCP 8080 | Dashboard lapangan (opsional) | Browser pilot dan operator |

Jalur remote ke server (pilih satu):

| Pilihan | Kelebihan | Perhatian |
| --- | --- | --- |
| Internet publik | Paling sederhana | Server punya IP publik; wajib TLS dan firewall ketat |
| VPN | Server tidak terbuka ke internet | Remote atau router lapangan harus tersambung VPN |
| 4G/LTE privat atau APN khusus | Bisa di luar jangkauan Wi-Fi | Perlu kerja sama operator seluler |

Perkiraan bandwidth upload dari lapangan sekitar 3–5 Mbps per drone saat live video; telemetri dan perintah sangat kecil.

## Model integrasi dan pembagian peran

**Usulan: integrasi bertahap.** Tahap 1 command center memakai dashboard lapangan SRND supaya cepat jalan. Tahap 2 tim command center membangun panel drone sendiri di atas Bridge API, sementara dashboard SRND tetap dipakai pilot di lapangan.

| Opsi | Siapa membuat | Kelebihan | Kekurangan |
| --- | --- | --- | --- |
| A. Panel di dalam command center | Tim command center | Satu layar untuk operator; peta dan tampilan sesuai sistem mereka; data drone menyatu dengan sensor lain | Perlu waktu mempelajari API; kendali sensitif ikut dibangun ulang |
| B. Dashboard terpisah | SRND | Sudah tersedia; SRND menguasai perilaku drone | Operator membuka dua aplikasi; data drone tidak menyatu |
| C. Bertahap (A + B) | Tahap 1 SRND, tahap 2 tim command center | Bisa dipakai segera; integrasi mendalam menyusul | Perlu kesepakatan fitur tiap tahap |

Pembagian fungsi di tahap 2:

| Layar | Fungsi |
| --- | --- |
| Command center | Posisi drone di peta, video live, status dan peringatan, perintah tingkat tinggi: terbang ke titik, jalankan misi atau rute, pulang, STOP |
| Dashboard lapangan SRND | Kendali yang butuh keahlian pilot: joystick, takeoff, uji perangkat |
| Bridge API | Menjaga keselamatan di kedua sisi: kunci kendali, batas terbang, STOP/RTH selalu bisa |

Dashboard lapangan SRND sudah tersedia sebagai aplikasi web dengan menu Operasi (peta, video, tombol terbang, kamera, gimbal, joystick, rute, AI), Misi, Media, Peringatan, Audit, dan Admin. Dashboard ini hanya memakai Bridge API, sehingga juga menjadi contoh nyata pemakaian setiap endpoint.

Pembagian tanggung jawab:

| Pekerjaan | SRND | Tim command center |
| --- | --- | --- |
| Bridge (API, koneksi drone, video, media) | Membangun dan memelihara | Memakai lewat API |
| Dokumentasi API dan simulator drone | Menyediakan dan memperbarui | Memakai untuk pengembangan |
| Panel drone di command center | Mendampingi, menjawab pertanyaan API | Membangun |
| Dashboard lapangan | Membangun dan memelihara | – |
| Server dan jaringan | Script instalasi, panduan | Menyediakan server dan akses jaringan |
| Uji integrasi dan uji lapangan | Bersama | Bersama |
| SOP operasi drone | Menyusun draf | Menyetujui dan menerapkan |

## Langkah integrasi dan contoh kode

**Tim command center bisa mulai tanpa drone memakai simulator SRND, lalu beralih ke drone asli tanpa mengubah kode.**

1. **Terima akses:** API key (viewer dulu, lalu pilot), alamat bridge uji, dan dokumen ini.
2. **Coba di Swagger** (`/api/docs`): masukkan API key, panggil `GET /api/v1/health` dan `GET /api/v1/devices`.
3. **Tampilkan drone di peta:** buka WebSocket dan gerakkan ikon dari pesan `telemetry`, atau ambil `GET /api/v1/telemetry.geojson` tiap 1–2 detik.
4. **Tampilkan video:** ambil alamat dari `GET /api/v1/devices/{gw}/live`; RTSP ke VMS atau WebRTC di browser.
5. **Tampilkan status dan peringatan:** pesan `alert`, `progress`, `device`, `route`.
6. **Tambahkan perintah:** mulai dari yang aman (foto, zoom), lalu terbang ke titik, misi, RTH, STOP. Tangani `ok: false` dan tampilkan `result_text`.
7. **Uji dengan simulator SRND:** simulator meniru remote dan drone, termasuk penolakan dengan kode error.
8. **Uji integrasi bersama** dengan drone asli.
9. **Pindah ke server on-prem:** cukup ganti alamat bridge dan API key.

Pola integrasi yang disarankan:

| Kebutuhan | Cara |
| --- | --- |
| Peta situasi | WebSocket `telemetry`, atau GeoJSON tiap 1–2 detik |
| Video wall | `live/start`, lalu alamat RTSP sebagai kamera di VMS |
| Patroli dari peta | Operator menggambar titik, `POST .../route` dengan `finish: loop`; pantau pesan `route` |
| Perintah dari peta | `authority/flight` sekali, lalu `flyto`; tombol STOP dan RTH selalu terlihat |
| Alarm | Teruskan pesan `alert` ke sistem alarm command center |
| Pemantauan saja | API key peran viewer |

Contoh curl (uji cepat dari terminal):

```bash
S=http://<alamat-server>:8000; K="X-API-Key: acc_xxxxx"; GW=<SN-remote>

curl -s -H "$K" $S/api/v1/devices
curl -s -H "$K" -X POST $S/api/v1/devices/$GW/live/start \
     -H 'Content-Type: application/json' -d '{"lens":"zoom"}'
curl -s -H "$K" -X POST $S/api/v1/devices/$GW/authority/flight \
     -H 'Content-Type: application/json' -d '{}'
curl -s -H "$K" -X POST $S/api/v1/devices/$GW/flyto \
     -H 'Content-Type: application/json' \
     -d '{"lat":-6.9146,"lon":107.6099,"height":40,"speed":6}'
curl -s -H "$K" -X POST $S/api/v1/devices/$GW/rth
```

Contoh JavaScript (aplikasi web command center):

```javascript
const BRIDGE = "http://<alamat-server>:8000", KEY = "acc_xxxxx", GW = "<SN-remote>";
const H = { "X-API-Key": KEY, "Content-Type": "application/json" };

async function cmd(path, body = {}) {
  const r = await fetch(`${BRIDGE}/api/v1/devices/${GW}/${path}`,
                        { method: "POST", headers: H, body: JSON.stringify(body) });
  const res = await r.json();
  if (!r.ok) throw new Error(`${r.status}: ${res.detail}`);
  if (!res.ok) showError(`Ditolak drone (${res.result}): ${res.result_text}`);
  return res;
}
await cmd("authority/flight");
await cmd("flyto", { lat: -6.9147, lon: 107.6098, height: 30, speed: 5 });

const ws = new WebSocket(`ws://<alamat-server>:8000/api/v1/ws?api_key=${KEY}`);
ws.onmessage = (e) => {
  const m = JSON.parse(e.data);
  if (m.type === "telemetry" && m.gateway === GW)
    moveDroneMarker(m.data.latitude, m.data.longitude, m.data.elevation);
  if (m.type === "alert") showAlert(m.level, m.text);
  if (m.type === "progress") showProgress(m.method, m.data);
};
```

Contoh Python (layanan backend):

```python
import json, requests, websocket   # pip install requests websocket-client

S, KEY, GW = "http://<alamat-server>:8000", "acc_xxxxx", "<SN-remote>"
H = {"X-API-Key": KEY}
print(requests.get(f"{S}/api/v1/devices", headers=H).json())

ws = websocket.create_connection(f"ws://<alamat-server>:8000/api/v1/ws?api_key={KEY}")
while True:
    m = json.loads(ws.recv())
    if m["type"] == "telemetry" and m.get("gateway") == GW:
        d = m["data"]
        print(d.get("latitude"), d.get("longitude"), d.get("elevation"))
```

## Glosarium

| Istilah | Arti |
| --- | --- |
| Autel Cloud API | Spesifikasi resmi Autel untuk mengendalikan drone dari server pihak ketiga lewat MQTT |
| Cloud Service | Menu di aplikasi UAV pada remote yang menjalankan Cloud API di sisi drone |
| Bridge API | Aplikasi SRND yang menerjemahkan Cloud API menjadi REST dan WebSocket |
| Client / server | Client memulai koneksi dan mengirim permintaan; server menunggu dan menjawab |
| MQTT | Protokol pesan ringan yang dipakai remote dan bridge |
| MQTT broker | Server pengantar pesan MQTT (Mosquitto); tidak memahami isi pesan |
| Gateway (`gw`) | Nomor seri remote; dipakai sebagai alamat perangkat di API |
| REST | Pola panggilan HTTP tanya-jawab, untuk perintah dan permintaan data |
| GET / POST / PUT / PATCH / DELETE | Jenis permintaan HTTP: baca / perintah atau buat / ganti / ubah sebagian / hapus |
| Endpoint | Satu alamat API untuk satu fungsi, misalnya `POST /api/v1/devices/{gw}/rth` |
| JSON | Format teks data yang dipakai di permintaan dan jawaban |
| WebSocket | Koneksi yang tetap terbuka, untuk data real-time dari server |
| API key | Kunci akses untuk sistem lain, menggantikan login pengguna |
| Token | Tanda masuk sementara hasil login pengguna |
| Swagger | Halaman dokumentasi API interaktif di `/api/docs` |
| RTMP | Protokol video dari remote ke server |
| RTSP / WebRTC / HLS | Protokol video dari server ke penonton: VMS, browser jeda rendah, browser kompatibel |
| S3 / MinIO | Penyimpanan file foto/video bergaya Amazon S3, berjalan di server sendiri |
| DRC | Direct Remote Control: kendali joystick dari server, 10 perintah per detik |
| WPML / .kmz | Format file misi waypoint Autel |
| HMS | Health Management System: peringatan kesehatan drone |
| RTH | Return to Home: pulang ke titik takeoff dan mendarat |
| Kunci kendali | Aturan satu operator memegang kendali terbang pada satu waktu |
| Telemetri | Data kondisi drone yang dikirim terus-menerus: posisi, ketinggian, baterai |
| GeoJSON | Format standar data peta, bisa langsung ditampilkan di aplikasi peta |
| VMS / NVR | Sistem pengelola video / perekam video jaringan milik command center |
