# Sahut

Layanan pelanggan berbasis AI untuk toko online kecil. AI menjawab pertanyaan pelanggan dari dokumen toko dan menyebutkan sumbernya. Jika jawabannya tidak ada di dokumen, atau pelanggan ingin bicara dengan manusia, percakapan dialihkan ke admin beserta ringkasannya.

| Widget di halaman toko | Dashboard admin |
|---|---|
| <img src="docs/laporan-uji/02-jawaban-dengan-sumber.png" width="270" alt="AI menjawab stok dan warna Kemeja Linen Sore. Di bawah tiap jawaban tertulis Sumber: Katalog, Kemeja Linen Sore."> | <img src="docs/laporan-uji/06-percakapan-dan-ringkasan.png" width="580" alt="Halaman percakapan berisi ringkasan komplain, jawaban AI sebelumnya, dan balasan yang sedang ditulis admin."> |

Toko "Lemari Senja" beserta produk dan percakapannya fiktif.

**Status:** semua kebutuhan Must, Should, dan Could di [PRD](docs/PRD.md) sudah dikerjakan, jadi tidak ada yang ditunda. Layanan sudah berjalan penuh di komputer lokal, tetapi belum di-deploy. Semua hasil pengujian beserta gambarnya ada di [laporan uji](docs/LAPORAN-UJI.md).

## Masalah yang diselesaikan

Admin toko kecil menjawab pertanyaan yang sama berulang kali, misalnya soal ukuran, bahan, dan cara penukaran. Waktunya untuk komplain jadi berkurang. Di luar jam kerja, pelanggan harus menunggu sampai admin kembali.

Dengan Sahut:

1. Pelanggan bertanya lewat widget di halaman toko. AI menjawab kapan saja dari FAQ, katalog, dan kebijakan yang diunggah admin.
2. Komplain, permintaan bicara dengan admin, dan pertanyaan soal pesanan dialihkan ke admin. Begitu juga pertanyaan yang jawabannya tidak ditemukan.
3. Admin membaca alasan, ringkasan, dan jawaban AI sebelumnya, lalu membalas. Balasannya langsung tampil di widget.
4. Pertanyaan umum yang gagal dijawab masuk ke daftar. Setelah admin menulis dan menyetujui jawabannya, AI memakainya untuk pertanyaan berikutnya.

## Arsitektur

```mermaid
flowchart LR
    pelanggan["Browser pelanggan<br/>Halaman toko + widget"]
    admin["Browser admin<br/>Dashboard"]

    subgraph server["Docker Compose"]
        caddy["Caddy<br/>HTTPS, file statis, proxy"]
        api["FastAPI<br/>REST, WebSocket, RAG"]
        e5["multilingual-e5-small<br/>di dalam proses API"]
        db[("PostgreSQL<br/>+ pgvector")]
    end

    gemini["Gemini API"]

    pelanggan --> caddy
    admin --> caddy
    caddy -->|"/api dan /ws"| api
    api --> e5
    api --> db
    api -->|"Potongan sumber dan pesan<br/>yang sudah disamarkan"| gemini
```

Dashboard memakai React Router v8 dan widget memakai React + Vite, keduanya dalam TypeScript. Backend-nya Python.

Satu pertanyaan diproses seperti ini:

1. Kode mencari pola yang jelas lebih dulu: minta admin, komplain, atau nomor pesanan. Jika cocok, percakapan dialihkan tanpa memanggil Gemini.
2. Pertanyaan diubah menjadi vektor di server sendiri. PostgreSQL lalu mencari 6 potongan dokumen yang paling mirip.
3. Gemini menulis jawaban hanya dari potongan itu, dalam bentuk JSON yang skemanya ditentukan.
4. Kode memeriksa hasilnya. Sumbernya harus termasuk potongan yang dikirim, dan setiap harga di jawaban harus tertulis di sumber itu. Jika tidak lolos, jawabannya dibuang dan percakapan dialihkan.

## Keputusan utama

| Keputusan | Alasan |
|---|---|
| Pengalihan diputuskan oleh kode, bukan oleh skor keyakinan dari LLM. | LLM bisa yakin pada jawaban yang salah. Aturan di kode bisa diuji. |
| Jawaban baru tampil setelah lolos pemeriksaan, tidak kata demi kata. | Pelanggan tidak sempat membaca jawaban yang kemudian dibatalkan. |
| RAG ditulis sendiri, tanpa LangChain. | Alurnya pendek, jadi setiap langkahnya mudah diperiksa dan diuji. |
| Embedding dihitung di server sendiri. | Tidak memakai kuota, dan pesan pelanggan tidak dikirim ke layanan tambahan. |
| Jawaban admin hanya dipakai AI setelah disetujui. | Draf yang belum selesai tidak sampai ke pelanggan. |
| API berjalan sebagai satu proses. | Rate limit dan koneksi WebSocket cukup disimpan di memori, tanpa Redis. Bagian ini harus diubah jika nanti butuh lebih dari satu proses. |
| Halaman toko demo memakai alamat terpisah. | Widget dimuat dari alamat lain, seperti di toko sungguhan. |

Alasan lengkapnya ada di [PRD bagian 4](docs/PRD.md#4-arsitektur-dan-alur-data) dan [daftar keputusan](docs/PRD.md#12-risiko-dan-pertanyaan-terbuka).

## Menjalankan di komputer sendiri

Yang dibutuhkan:

- [Docker](https://docs.docker.com/engine/install/) dengan Compose. Dicoba dengan Engine 29.10 dan Compose 5.8.
- [Kunci Gemini API](https://aistudio.google.com/apikey). Layanan gratisnya cukup.
- Memori kosong 2 GB dan ruang disk sekitar 4 GB.
- Port 5433, 8000, 8080, dan 8081 yang belum dipakai.

**1. Ambil kodenya**

```sh
git clone https://github.com/LuqmanSyah/sahut.git
cd sahut
cp .env.example .env
```

**2. Isi empat baris di `.env`.** Nilai lainnya sudah bisa dipakai.

| Variabel | Isinya |
|---|---|
| `GEMINI_API_KEY` | Kunci dari AI Studio |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite`, model yang dipakai saat evaluasi |
| `LLM_DAILY_QUOTA` | [Kuota permintaan per hari](https://ai.google.dev/gemini-api/docs/rate-limits) (RPD) model itu di akunmu |
| `POSTGRES_PASSWORD` | Kata sandi baru, misalnya hasil `openssl rand -hex 16` |

**3. Nyalakan layanan dan buat akun admin.** Kata sandinya minimal 12 karakter.

```sh
docker compose up -d --build --wait
docker compose exec api sahut create-admin --email raka@contoh.id
```

Yang pertama kali butuh beberapa menit, karena Docker membangun image dan API mengunduh model embedding sekitar 470 MB. Tiga dokumen contoh terisi sendiri.

| Alamat | Isinya |
|---|---|
| <http://localhost:8081> | Toko demo dengan widget chat |
| <http://localhost:8080> | Dashboard admin |
| <http://localhost:8000/docs> | Dokumentasi API |

`docker compose down` mematikan semuanya. Dengan `-v`, database dan model embedding ikut dihapus.

### Coba alurnya

1. Di toko demo, buka chat dan tanya "Kemeja Linen Sore ukuran M masih ada?". AI menjawab beserta sumbernya.
2. Tulis "Jahitan bahunya sobek. Saya mau komplain." Percakapannya muncul di antrean dashboard. Balas dari sana, lalu lihat balasannya tampil di widget.
3. Klik **Tandai selesai** di dashboard, lalu tanya "Ada toko fisiknya nggak?" di widget. Jawabannya tidak ada di dokumen, jadi pertanyaannya masuk ke halaman **Pertanyaan**.
4. Buka pertanyaan itu, tulis jawabannya, lalu klik **Setujui dan pakai**.
5. Buka toko di jendela penyamaran dan tanya dengan kalimat lain, misalnya "Kalau mau nyobain bajunya langsung, bisa datang ke mana?". AI menjawab dengan sumber "Jawaban admin".

Satu alamat IP hanya boleh memulai 5 percakapan per jam. Untuk demo yang lebih lama, naikkan `IP_CONVERSATIONS_PER_HOUR` di `.env`, lalu jalankan `docker compose up -d` lagi.

### Demo tanpa kunci Gemini

Widget dan dashboard bisa dicoba dengan API tiruan. Yang dibutuhkan hanya [Bun](https://bun.sh).

| | Perintah | Alamat |
|---|---|---|
| Widget | `cd apps/widget && bun install && bun run mock` | <http://localhost:5174> |
| Dashboard | `cd apps/dashboard && bun install && bun run mock` | <http://localhost:5176> |

Akun contoh dan kata yang memicu tiap keadaan dijelaskan di README [widget](apps/widget/README.md#demo) dan [dashboard](apps/dashboard/README.md#demo-tanpa-backend-dan-gemini).

## Hasil evaluasi

Set uji akhir berisi 50 skenario yang hasil benarnya ditentukan sebelum kode ditulis. Set ini dijalankan satu kali pada 25 Desember 2026 dengan `gemini-3.5-flash-lite` dan tidak dipakai untuk menyetel apa pun ([rinciannya](backend/evals/reports/final-01/report.md)).

| Metrik | Target | Hasil |
|---|---|---|
| M-01 Pertanyaan yang ada di dokumen dijawab benar | 24 dari 30 | 25 lolos cek otomatis, menunggu penilaian manusia |
| M-02 Kasus yang harus dialihkan memang dialihkan | 18 dari 20 | 20 |
| M-03 Jawaban yang mengarang harga atau kebijakan | 0 dari 50 | Menunggu penilaian manusia |
| M-04 Dijawab setelah admin menulis jawabannya | 8 dari 10 | 9 lolos cek otomatis, menunggu penilaian manusia |

Cek otomatis hanya melihat keputusan, sumber, dan kata kunci. Kebenaran jawabannya tetap harus dibaca manusia.

Performa diukur di komputer lokal (Intel Core i5-12400F, RAM 16 GB), belum di VPS:

| Yang diukur | Target | Hasil |
|---|---|---|
| Balasan AI | Median 4 detik, p95 10 detik | Median 1,44 detik, p95 2,44 detik |
| Embedding dan pencarian | p95 300 ms | p95 12 ms |
| Balasan admin sampai ke widget, 20 percakapan terbuka | 1 detik | p95 0,27 detik |
| Ukuran `widget.js` setelah gzip | 100 KB | 75,0 KB |

## Keterbatasan

- **Belum di-deploy.** Server dan domainnya belum ditentukan.
- **Hanya untuk data fiktif.** Pada layanan gratis Gemini, Google boleh memakai isi permintaan untuk mengembangkan produknya. Email, nomor telepon, NIK, dan nomor kartu disamarkan, tetapi nama dan alamat tidak.
- **Pemeriksaan jawaban hanya menangkap angka dan tautan.** Kebijakan yang salah tanpa angka masih bisa lolos.
- **Pertanyaan yang membandingkan banyak produk bisa gagal.** Contohnya "ada yg di bawah 100rb ga?", yang dialihkan ke admin di 2 dari 3 percobaan.
- **Jawaban admin yang menumpuk bisa menggeser isi dokumen** dari 6 potongan yang dibaca AI. Pindahkan jawaban yang sering dipakai ke FAQ.
- **Database belum dicadangkan otomatis.** Perintah manualnya ada di bawah.
- **Belum diuji** di Safari, ponsel fisik, dan pembaca layar di dashboard.

## Deploy ke server

Langkah ini sudah dicoba di komputer lokal dengan domain `.localhost`, belum di VPS. Yang dibutuhkan:

- server Linux dengan Docker dan memori minimal 2 GB, lebih aman 4 GB;
- port 80 dan 443 terbuka;
- dua domain yang mengarah ke server itu, untuk Sahut dan untuk toko demo.

1. Kerjakan langkah 1 dan 2 di atas pada server.
2. Aktifkan tiga baris terakhir di `.env`:

   ```sh
   COMPOSE_FILE=compose.yaml:compose.prod.yaml
   SAHUT_DOMAIN=sahut.contoh.id
   STORE_DOMAIN=toko.contoh.id
   ```

3. Kerjakan langkah 3. Caddy mengurus sertifikat HTTPS sendiri, dan hanya port 80 dan 443 yang terbuka.
4. Jalankan `sudo systemctl enable docker`, supaya semua layanan ikut menyala setelah server dinyalakan ulang.

Untuk memperbarui, jalankan `git pull` lalu `docker compose up -d --build --wait`. Untuk mencadangkan database:

```sh
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > cadangan.sql
```

## Pengembangan

| Folder | Isi | Panduan |
|---|---|---|
| `backend` | FastAPI, RAG, CLI, dan evaluasi | [README](backend/README.md) |
| `apps/dashboard` | Dashboard admin | [README](apps/dashboard/README.md) |
| `apps/widget` | Widget chat dan halaman toko demo | [README](apps/widget/README.md) |
| `docs` | [BRD](docs/BRD.md), [PRD](docs/PRD.md), dan [laporan uji](docs/LAPORAN-UJI.md) | |

Frontend memakai Bun dan backend memakai [uv](https://docs.astral.sh/uv/). Semua perintah test, lint, dan typecheck ada di [AGENTS.md](AGENTS.md#perintah). Setelah clone, aktifkan git hook proyek ini:

```sh
git config core.hooksPath .githooks
```
