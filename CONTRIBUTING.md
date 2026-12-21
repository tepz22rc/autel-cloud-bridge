# Cara Kerja Tim

## Alur harian
1. Ambil perubahan terbaru: `git checkout main && git pull`
2. Buat branch untuk setiap tugas:
   - `feat/<nama>` fitur baru, contoh `feat/orbit-poi`
   - `fix/<nama>` perbaikan, contoh `fix/live-lens-ir`
   - `docs/<nama>` dokumentasi
3. Kerjakan, lalu cek sebelum commit:
   ```bash
   make test
   make lint
   ```
4. Commit dengan pesan jelas (bahasa Indonesia atau Inggris), contoh:
   `fix: live stream gagal saat ganti lensa IR (kode 560008)`
5. `git push -u origin <branch>`, lalu buat **Pull Request** ke `main` di GitHub.
6. Minimal **1 orang lain** review sebelum merge. CI (test otomatis) harus hijau.

## Aturan wajib
- **Jangan commit `.env`, password, API key, atau `mosquitto/passwd`.** Kalau terlanjur, segera beri tahu admin untuk mengganti password-nya. Menghapus file dari commit berikutnya tidak menghapusnya dari riwayat Git.
- **Kode keselamatan terbang** butuh review dari orang yang ikut uji lapangan:
  - STOP (`fly_to_point_stop`), RTH, dan `drone_emergency_stop` harus selalu bisa dikirim pilot mana pun, tanpa kunci kendali.
  - Batas tinggi/jarak/kecepatan (`validate_target`, `validate_route`, `LIMIT_*`) divalidasi di server, bukan hanya di UI.
  - DRC: stik kembali ke nol bila tidak ada update 0,4 detik.
  - Setiap perintah ke drone lewat `run()` supaya tercatat di audit.
  Test di `tests/test_api.py` menjaga sebagian aturan ini. Jangan dihapus.
- **Jangan menebak nama field Autel.** Cek dokumentasi resmi Cloud API dulu. Kalau belum terbukti di drone asli, tulis komentar `# BELUM DIVERIFIKASI di unit asli`.
- **Simulator (`fake_remote.py`) hanya ke bridge lokal/sandbox**, jangan ke server operasional.
- Perubahan API (endpoint baru, field baru, event WebSocket baru) wajib diperbarui di `autel-bridge/docs/INTEGRATION.md`, karena tim command center bergantung pada dokumen itu.

## Konvensi kode
- Python: nama variabel/fungsi bahasa Inggris, pesan ke pengguna bahasa Indonesia.
- Endpoint baru: `tags=[...]`, docstring singkat, body pakai model Pydantic.
- Event real-time baru: `bridge.emit({"type": "...", ...})`.
- Dashboard: JavaScript biasa tanpa build step; semua panggilan API lewat `api()` / `cmd()` di `app.js`.

## Rilis ke server
1. Merge ke `main`, perbarui `CHANGELOG.md`, beri tag: `git tag v0.2.0 && git push --tags`.
2. Di server: `git pull` (atau upload ulang folder), lalu `docker compose up -d --build`. Detail di `docs/DEPLOY.md`.
