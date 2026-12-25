# Widget Sahut

Widget chat dalam satu file script. Dirender di Shadow DOM, sehingga gayanya tidak bercampur dengan halaman toko.

## Memasang

```html
<script src="https://alamat-sahut/widget.js" async></script>
```

Widget memakai domain asal script sebagai alamat API. Jika API ada di alamat lain, tambahkan `data-api-url`. Domain toko harus terdaftar di `WIDGET_ORIGINS`.

Token percakapan disimpan di `localStorage` domain toko, sehingga script lain di halaman itu bisa membacanya.

## Demo

Jalankan perintah dari `apps/widget` setelah `bun install`.

**Tanpa backend dan Gemini.** `bun run mock`, lalu buka <http://localhost:5174>. State dipicu dengan kata di dalam pesan:

| Kata       | Yang terjadi                                     |
| ---------- | ------------------------------------------------ |
| `admin`    | Dialihkan ke admin                               |
| `balas`    | Admin membalas, setelah dialihkan                |
| `selesai`  | Percakapan selesai, setelah dialihkan            |
| `gangguan` | AI tidak tersedia                                |
| `batas`    | Rate limit 5 detik                               |
| `proses`   | AI masih memproses pesan sebelumnya              |
| `gagal`    | Gagal terkirim, lalu berhasil saat dikirim ulang |
| `putus`    | Koneksi putus 6 detik                            |
| `lama`     | Balasan datang setelah 4 detik                   |
| `diam`     | AI berhenti tanpa balasan                        |

**Dengan backend asli.** `docker compose up -d --build --wait` dari akar repo menyajikan toko demo di <http://localhost:8081>. Untuk pengembangan, nyalakan API sesuai [README backend](../../backend/README.md), pastikan `WIDGET_ORIGINS` memuat `http://localhost:5173`, jalankan `bun run dev`, lalu buka <http://localhost:5173>.

## Pemeriksaan

```sh
bun run typecheck
bun run lint
bun run test
bun run test:browser
bun run build
```

`test:browser` memakai Google Chrome yang terpasang dan API tiruan. `build` gagal jika script lebih dari 100 KB setelah gzip (NF-05).

Diuji pada 25 Desember 2026, kecuali Orca pada 23 Desember 2026:

| Pemeriksaan                | Hasil                                                   |
| -------------------------- | ------------------------------------------------------- |
| Ukuran script setelah gzip | 75,0 KB                                                 |
| Chrome, API tiruan         | 19 dari 19 lulus                                        |
| Firefox, API tiruan        | 19 dari 19 lulus                                        |
| axe WCAG 2.2 AA            | Tidak ada pelanggaran di state yang diuji               |
| Lebar 320 px dan zoom 200% | Tidak ada gulir horizontal, kolom pesan tetap terlihat  |
| Orca di Chrome             | Pesan baru, indikator mengetik, dan kesalahan dibacakan |

Belum diuji: Safari, ponsel fisik, NVDA, dan VoiceOver. Balasan admin dan status selesai dengan API asli diuji dari [dashboard](../dashboard/README.md#pemeriksaan) lewat `bun run test:e2e`.
