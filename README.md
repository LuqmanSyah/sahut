# Sahut

Layanan pelanggan berbasis AI untuk toko online, dengan chat RAG, pengalihan ke agen manusia, dan dasbor admin.

**Status:** Dalam pengembangan

## Menjalankan API

Butuh Docker. Salin `.env.example` menjadi `.env`, lalu isi `GEMINI_API_KEY`, `GEMINI_MODEL`, `POSTGRES_PASSWORD`, dan `LLM_DAILY_QUOTA`.

```sh
docker compose up -d --build --wait
docker compose exec api sahut create-admin --email raka@contoh.id
```

Buka <http://localhost:8000/docs>. Langkah demo ada di [backend/README.md](backend/README.md). Saat pertama kali menyala, API mengunduh model embedding sekitar 470 MB.

## Setelah clone

Aktifkan git hook proyek ini:

```sh
git config core.hooksPath .githooks
```
