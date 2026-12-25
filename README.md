# Sahut

Layanan pelanggan berbasis AI untuk toko online, dengan chat RAG, pengalihan ke agen manusia, dan dasbor admin.

**Status:** Semua kebutuhan Must, Should, dan Could di [PRD](docs/PRD.md) sudah dikerjakan, jadi tidak ada yang ditunda. Yang tersisa adalah penilaian manusia untuk [hasil set uji akhir](backend/evals/reports/final-01/report.md) dan deploy (Tahap 6).

## Menjalankan API

Butuh Docker. Salin `.env.example` menjadi `.env`, lalu isi `GEMINI_API_KEY`, `GEMINI_MODEL`, `POSTGRES_PASSWORD`, dan `LLM_DAILY_QUOTA`.

```sh
docker compose up -d --build --wait
docker compose exec api sahut create-admin --email raka@contoh.id
```

Buka <http://localhost:8000/docs>. Langkah demo ada di [backend/README.md](backend/README.md). Saat pertama kali menyala, API mengunduh model embedding sekitar 470 MB.

## Mencoba widget

Butuh Bun. Dari `apps/widget`, jalankan `bun install` lalu `bun run mock`, dan buka <http://localhost:5174>. Demo ini memakai API tiruan. Cara memakai backend asli ada di [apps/widget/README.md](apps/widget/README.md).

## Mencoba dashboard

Butuh Bun. Dari `apps/dashboard`, jalankan `bun install` lalu `bun run mock`, dan buka <http://localhost:5176>. Demo ini memakai API tiruan. Akun contoh dan cara memakai backend asli ada di [apps/dashboard/README.md](apps/dashboard/README.md).

## Setelah clone

Aktifkan git hook proyek ini:

```sh
git config core.hooksPath .githooks
```
