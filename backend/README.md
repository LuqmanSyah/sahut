# Sahut lewat terminal

Jalankan perintah dari `backend/` dengan Python 3.13 dan lingkungan uv yang sudah terpasang. Salin `.env.example` di akar repo menjadi `.env`. Isi `GEMINI_API_KEY` dan `GEMINI_MODEL` untuk bertanya dan melakukan evaluasi. Gunakan data fiktif saja.

```sh
uv run sahut calibrate --output /tmp/skor-sahut.json
uv run sahut ask "Bisa tukar ukuran?"
uv run sahut ask
```

Ketik `/keluar` untuk mengakhiri sesi interaktif. Setelah pengalihan, sesi dimulai lagi tanpa riwayat. CLI hanya memperagakan keputusan pengalihan.

Kalibrasi mengukur pencarian pada 30 kasus dev tanpa Gemini. Indeks dibuat ulang di memori dari `data/documents/`. Model E5 memakai cache Hugging Face terlebih dahulu. Untuk bekerja tanpa jaringan, siapkan kedua berkas ONNX dan tokenizer di cache lalu atur `HF_HUB_OFFLINE=1`. Perintah `ask` dan `eval` membutuhkan akses Gemini.

## Evaluasi

Pilih `RETRIEVAL_MIN_SCORE` di `.env` dari sebaran skor dev. Nilai bawaannya 0.79. Pada set dev, skor terendah pertanyaan yang bisa dijawab adalah 0.818, sedangkan pertanyaan yang harus dialihkan mencapai 0.894. Karena bertumpang tindih, ambang ini hanya menyaring pesan yang jelas di luar topik dan sisanya disaring LLM serta verifikasi. Catat alasan pemilihannya dalam perintah evaluasi.

```sh
uv run sahut eval --run-id dev-01 --attempts 3 --threshold-note "Di bawah skor terendah pertanyaan dev yang bisa dijawab (0.818)"
uv run sahut report --run-id dev-01
```

Di `evals/reports/dev-01/`, progres tersimpan di `results.json`. Isi kolom `benar` dan `mengarang` di `review.csv` dengan `y` atau `n`, lalu jalankan `report` untuk memperbarui `report.md`. Satu penilaian berlaku untuk jawaban identik pada kasus yang sama. Cek otomatis tidak menentukan kebenaran jawaban.

Ulangi perintah evaluasi yang sama untuk melanjutkan setelah kuota harian pulih (kode keluar 3) atau gangguan layanan teratasi (kode 4). Gunakan ID baru jika konfigurasi, prompt, dokumen, atau set uji berubah. Set akhir terkunci tanpa `--allow-final` dan hanya dipakai pada tahap yang ditetapkan PRD.

## Pemeriksaan

```sh
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
```
