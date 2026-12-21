# Uji Lapangan dengan Drone Asli

Tracker lengkap (87 tes, kolom Pass/Fail dan kode error):
**Autel Bridge – Real-Drone Field Test Tracker** (spreadsheet internal tim)
(bisa di-download sebagai .xlsx)

## Urutan tahap (dari paling aman)

| Tahap | Isi | Kondisi drone |
|---|---|---|
| 0 | Server, koneksi remote, telemetri, WebSocket, peran, audit, HMS | menyala |
| 1 | Kendali payload, kamera, zoom, gimbal, live video, AI | di darat, **baling-baling dilepas** |
| 2 | Kendali terbang, takeoff, flyto, stop, batas server, RTH, **ambil alih dengan remote (F-09)** | terbang rendah |
| 3 | Kamera dan AI saat terbang | hover |
| 4 | Joystick DRC | hover ≥ 20 m |
| 5 | Rute multi-titik | terbang |
| 6 | Misi waypoint (WPML) | terbang |
| 7 | Upload media | – |
| 8 | Marker peta, app pilot (eksperimental) | – |
| 9 | Restart server, putus jaringan, pesan error | hover |
| 10 | Integrasi command center | terbang |

## Aturan
- **F-09 (pilot mengambil alih dengan remote) wajib lulus** sebelum tes terbang yang panjang, DRC, atau demo.
- **D-07 (emergency stop) jangan dijalankan** sebelum dipastikan perintah itu membuat drone mengerem, bukan mematikan motor.
- Sebelum terbang, di aplikasi UAV: obstacle avoidance ON, aksi sinyal hilang = RTH, ketinggian RTH di atas rintangan, RTH baterai lemah ON.
- Untuk demo, perketat batas server (lihat `docs/DEPLOY.md` → Tugas admin).
- Catat kode dan teks error setiap kegagalan di tracker, lalu buat *issue* di GitHub dengan label `field-test`.

## Pelaporan bug dari lapangan
Buat issue dengan isi:
1. ID tes (mis. `M-03`)
2. Langkah yang dilakukan
3. Respons API (`result`, `result_text`) atau pesan di dashboard
4. Potongan log: `docker compose logs --tail 50 bridge`
5. Versi firmware remote dan aplikasi UAV
