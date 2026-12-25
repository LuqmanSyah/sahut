# Backend Sahut

## API

Dari akar repo, `docker compose up -d --build --wait` menyalakan PostgreSQL, API, dan Caddy yang menyajikan dashboard dan toko demo. Migrasi database berjalan otomatis saat API menyala, dan toko yang belum punya dokumen diisi tiga dokumen contoh dari `data/documents/`. Untuk pengembangan, nyalakan database saja lalu jalankan API dari `backend/`:

```sh
docker compose up -d --wait db
uv run uvicorn sahut.api.app:create_app --factory --reload --no-access-log
```

Jalankan satu proses saja, karena rate limit dan koneksi WebSocket disimpan di memori. Akun admin dibuat dengan `uv run sahut create-admin --email raka@contoh.id`, atau `docker compose exec api sahut create-admin --email raka@contoh.id` jika API berjalan di Docker.

### Demo lewat /docs

Buka <http://localhost:8000/docs> dengan alamat `localhost`, bukan `127.0.0.1`, agar cocok dengan `ADMIN_ORIGINS` dan `WIDGET_ORIGINS`.

1. `POST /admin/login` dengan akun admin. Cookie sesi tersimpan di browser.
2. `GET /admin/documents` sampai ketiga dokumen contoh berstatus `active`.
3. `POST /admin/documents` untuk menambah dokumen lain. Pilih `type` yang sesuai dan isi `is_fictional` dengan `true`.
4. `POST /widget/conversations` dengan pertanyaan, lalu salin `token` dari balasannya.
5. Klik **Authorize**, tempel token, lalu lihat jawabannya di `GET /widget/conversation`.
6. `POST /widget/conversation/messages` dengan "Paket saya sampai mana ya?". Percakapan dialihkan dan statusnya menjadi `waiting_admin`.

Untuk mencoba jawaban admin:

1. Tanyakan sesuatu yang tidak ada di dokumen, misalnya "Ada toko fisiknya nggak?". Percakapan dialihkan, dan pertanyaannya muncul di `GET /admin/failed-questions`.
2. `PUT /admin/failed-questions/{id}/draft` dengan pertanyaan dan jawabannya. AI belum memakainya.
3. `POST /admin/failed-questions/{id}/approve` dengan isi draf yang sama, lalu tanyakan lagi dari percakapan baru. Sumber jawabannya "Jawaban admin".

Halaman `/docs` tidak bisa menampilkan WebSocket. Event `/ws/widget` dan `/ws/admin` diuji di `tests/api/test_ws.py`.

### Batas harian Gemini

Isi `LLM_DAILY_QUOTA` dengan kuota permintaan per hari (RPD) model di AI Studio. Hitungannya disimpan di tabel `llm_usage_daily`, sehingga tidak hilang saat server dinyalakan ulang. Hitungan direset pada tengah malam waktu Pasifik.

### Penghapusan otomatis

Percakapan dihapus 30 hari setelah pesan terakhirnya, beserta pertanyaan gagal dijawab yang belum disetujui. Jawaban yang sudah disetujui dan teks pertanyaannya tetap disimpan. Pemeriksaannya berjalan saat server menyala lalu setiap jam. Umurnya diatur dengan `RETENTION_DAYS`, dan log hanya mencatat jumlah yang dihapus.

### Pemakaian memori

Diukur pada 23 Desember 2026 di komputer lokal lewat Docker Compose, dengan LLM tiruan yang menunggu 1 detik. Belum diukur di VPS.

| Keadaan | API dan model embedding | PostgreSQL |
|---|---|---|
| Puncak saat menyala | 1.309 MiB | - |
| Diam setelah menyala | 981 MiB | 138 MiB |
| 20 percakapan bersamaan | 1.014 MiB | 146 MiB |
| Setelah dokumen 237 KB (150 bagian) | 1.081 MiB | 154 MiB |

Angka API adalah RSS proses, sedangkan angka PostgreSQL adalah seluruh memori container termasuk cache berkas. Model embedding berada di dalam proses API. Memuatnya saja menaikkan RSS dari 78 menjadi 877 MiB, hampir dua kali ukuran berkasnya. *Memory arena* ONNX Runtime dimatikan karena menahan memori setelah dokumen besar diproses: tanpa itu, RSS menetap di 1.448 MiB. Hasil embedding tidak berubah, tetapi embedding dokumen sekitar 17% lebih lambat.

Caddy memakai 22 MiB saat diam dan 60 MiB setelah pengukuran di bawah. Dengan sistem operasi, server 2 GB cukup tetapi sisanya sedikit. Server 4 GB lebih aman.

### Mengukur performa

`scripts/measure.py` mengukur waktu balasan AI (NF-01) serta waktu sampainya balasan admin ke widget (NF-04, NF-06) pada server yang sedang berjalan. Semua pesannya datang dari satu IP, jadi naikkan dulu `IP_CONVERSATIONS_PER_HOUR`, `IP_MESSAGES_PER_MINUTE`, dan `IP_MESSAGES_PER_DAY` di `.env`, lalu kembalikan setelah selesai.

```sh
uv run python scripts/measure.py --url http://localhost:8080 --store http://localhost:8081 --email raka@contoh.id --answers 20
uv run python scripts/measure.py --url http://localhost:8080 --store http://localhost:8081 --email raka@contoh.id --conversations 20 --rounds 10
```

Tiap perintah memakai sekitar 20 panggilan Gemini. Jalankan satu per satu, karena ringkasan percakapan yang dialihkan ikut memakai batas per menit. Jarak antar pertanyaan 5 detik, atau 12 per menit. Tambahkan `--pause 12` jika batas modelnya 5 per menit.

`calibrate` ikut mencetak waktu embedding dan pencarian (NF-02), tanpa Gemini. Untuk mengukurnya di dalam container, jalankan dari akar repo:

```sh
docker compose run --rm -v "$PWD/backend/evals:/app/backend/evals" api sahut calibrate
```

Dengan cara yang sama, `sahut eval` bisa dijalankan pada versi yang di-deploy. Hasil pengukuran ada di [laporan uji](../docs/LAPORAN-UJI.md#performa).

## CLI

Jalankan perintah dari `backend/` dengan Python 3.13 dan lingkungan uv yang sudah terpasang. Salin `.env.example` di akar repo menjadi `.env`. Isi `GEMINI_API_KEY` dan `GEMINI_MODEL` untuk bertanya dan melakukan evaluasi. Gunakan data fiktif saja.

```sh
uv run sahut calibrate --output /tmp/skor-sahut.json
uv run sahut ask "Bisa tukar ukuran?"
uv run sahut ask
```

Ketik `/keluar` untuk mengakhiri sesi interaktif. Setelah pengalihan, sesi dimulai lagi tanpa riwayat. CLI hanya memperagakan keputusan pengalihan.

`ask` mencari di memori sehingga tidak membutuhkan database. `calibrate` dan `eval` mencari dengan pgvector. Keduanya memuat ulang `data/documents/` ke database terpisah, `sahut_eval`, sehingga dokumen yang diunggah lewat API tidak memengaruhi hasil. Tambahkan `--search memory` untuk membandingkan dengan pencarian di memori.

Kalibrasi mengukur pencarian pada 31 pertanyaan dev tanpa Gemini. Model E5 memakai cache Hugging Face terlebih dahulu. Untuk bekerja tanpa jaringan, siapkan kedua berkas ONNX dan tokenizer di cache lalu atur `HF_HUB_OFFLINE=1`. Perintah `ask` dan `eval` membutuhkan akses Gemini.

## Evaluasi

Pilih `RETRIEVAL_MIN_SCORE` di `.env` dari sebaran skor dev. Nilai bawaannya 0.79. Pada set dev, skor terendah pertanyaan yang bisa dijawab adalah 0.818, sedangkan pertanyaan yang harus dialihkan mencapai 0.894. Karena bertumpang tindih, ambang ini hanya menyaring pesan yang jelas di luar topik dan sisanya disaring LLM serta verifikasi. Catat alasan pemilihannya dalam perintah evaluasi.

```sh
uv run sahut eval --run-id dev-01 --attempts 3 --threshold-note "Di bawah skor terendah pertanyaan dev yang bisa dijawab (0.818)"
uv run sahut report --run-id dev-01
```

Di `evals/reports/dev-01/`, progres tersimpan di `results.json`. Isi kolom `benar` dan `mengarang` di `review.csv` dengan `y` atau `n`, lalu jalankan `report` untuk memperbarui `report.md`. Satu penilaian berlaku untuk jawaban identik pada kasus yang sama. Cek otomatis tidak menentukan kebenaran jawaban.

Setelah semua pertanyaan selesai, evaluasi menyetujui jawaban admin dari set uji lalu menanyakannya lagi dengan kalimat berbeda (M-04). Bagian ini dilewati jika memakai `--search memory`, karena jawaban admin hanya ada di database.

Ulangi perintah evaluasi yang sama untuk melanjutkan setelah kuota harian pulih (kode keluar 3) atau gangguan layanan teratasi (kode 4). Gunakan ID baru jika konfigurasi, prompt, dokumen, atau set uji berubah. Set akhir terkunci tanpa `--allow-final` dan hanya dipakai pada tahap yang ditetapkan PRD.

## Pemeriksaan

Test memakai PostgreSQL dari Docker Compose. Tiap proses pytest membuat databasenya sendiri dan menghapusnya setelah selesai.

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts
```
