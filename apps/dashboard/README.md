# Dashboard Sahut

Dashboard admin Lemari Senja: antrean percakapan, balasan, dan dokumen toko. Dibuat dengan React Router v8 (`ssr: false`), sehingga hasil build-nya file statis di `build/client`.

Jalankan semua perintah dari `apps/dashboard` setelah `bun install`.

## Demo tanpa backend dan Gemini

`bun run mock`, lalu buka <http://localhost:5176>. Semua kata sandi diterima, kecuali `salah`. Email menentukan datanya:

| Email                     | Data                                       |
| ------------------------- | ------------------------------------------ |
| `raka@lemarisenja.test`   | 5 percakapan terbuka, 2 selesai, 4 dokumen |
| `kosong@lemarisenja.test` | Tidak ada antrean dan dokumen              |
| `ramai@lemarisenja.test`  | 60 percakapan terbuka                      |

Unggah file yang namanya memuat `rusak` untuk melihat penolakan. Kejadian lain dipicu dari konsol browser, misalnya:

```js
await fetch("/mock/handoff", { method: "POST", body: "Jahitannya sobek." });
await fetch("/mock/drop?seconds=5", { method: "POST" });
```

## Dengan backend asli

1. Nyalakan API dan buat akun admin sesuai [README backend](../../backend/README.md).
2. Tambahkan `http://localhost:5175` ke `ADMIN_ORIGINS` di `.env`, lalu nyalakan ulang API.
3. `bun run dev`, lalu buka <http://localhost:5175>.

`bun run dev` meneruskan `/api` dan `/ws` ke `http://localhost:8000`, karena cookie sesi hanya berlaku di satu domain.

## Cara kerjanya

- Data diambil lewat REST di `clientLoader`. Event WebSocket hanya menandai bahwa data perlu dimuat ulang.
- Jika pemuatan ulang gagal, data terakhir tetap tampil beserta pemberitahuannya.
- Tulisan yang belum terkirim disimpan di `sessionStorage` tab itu beserta ID pesannya, dan dihapus saat keluar. Mengirim ulang isi yang sama memakai ID yang sama, sehingga pelanggan tidak menerimanya dua kali.
- Daftar memuat paling banyak 1.000 baris.
- `app/lib/guard.ts` memeriksa bentuk setiap balasan server. Tipe TypeScript-nya diturunkan dari pemeriksa yang sama.
- Komponen di `app/components/ui` berasal dari shadcn/ui, lalu dipangkas ke varian yang dipakai.

## Pemeriksaan

```sh
bun run typecheck
bun run lint
bun run test
bun run test:browser
bun run test:e2e
```

`test:browser` memakai API tiruan. `test:e2e` memakai API dan PostgreSQL asli dengan LLM tiruan, jadi `docker compose up -d --wait db` harus sudah jalan. Keduanya memakai Google Chrome yang terpasang.

Diuji pada 25 Desember 2026:

| Pemeriksaan                     | Hasil                                     |
| ------------------------------- | ----------------------------------------- |
| Chrome, API tiruan              | 30 dari 30 lulus                          |
| Firefox, API tiruan             | 30 dari 30 lulus                          |
| Chrome, API asli bersama widget | 2 dari 2 lulus                            |
| axe WCAG 2.2 AA                 | Tidak ada pelanggaran di state yang diuji |
| Lebar 320 px                    | Tidak ada gulir horizontal                |

Belum diuji: Safari, ponsel fisik, dan pembaca layar.
