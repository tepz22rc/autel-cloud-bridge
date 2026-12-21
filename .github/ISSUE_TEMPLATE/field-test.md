---
name: Hasil uji lapangan gagal
about: Laporkan tes yang gagal di drone asli
labels: field-test
---

**ID tes:** (mis. M-03)

**Langkah yang dilakukan:**

**Yang terjadi:** (respons API `result` / `result_text`, atau pesan di dashboard)

**Yang diharapkan:**

**Log bridge:**
```
docker compose logs --tail 50 bridge
```

**Versi:** firmware remote …, aplikasi UAV …, bridge (git commit) …
