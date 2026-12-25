# Dashboard Sahut

Dashboard admin Lemari Senja: antrean percakapan, balasan, pertanyaan yang gagal dijawab, dan dokumen toko. Dibuat dengan React Router v8 (`ssr: false`), sehingga hasil build-nya file statis di `build/client`.

Dari akar repo, `docker compose up -d --build --wait` menyajikan hasil build itu bersama API di <http://localhost:8080>. Untuk pengembangan, jalankan semua perintah dari `apps/dashboard` setelah `bun install`.

## Demo tanpa backend dan Gemini

`bun run mock`, lalu buka <http://localhost:5176>. Semua kata sandi diterima, kecuali `salah`. Email menentukan datanya:

| Email                     | Data                                                     |
| ------------------------- | -------------------------------------------------------- |
| `raka@lemarisenja.test`   | 5 percakapan terbuka, 3 selesai, 5 pertanyaan, 6 dokumen |
| `kosong@lemarisenja.test` | Semua daftar kosong                                      |
| `ramai@lemarisenja.test`  | 60 percakapan terbuka dan 60 pertanyaan baru             |

Yang bisa dicoba:

- Unggah file yang namanya memuat `rusak` untuk melihat penolakan, atau `gagal` untuk pemrosesan yang gagal.
- Setujui jawaban yang memuat `gagal diproses` untuk melihat persetujuan yang gagal.
- Picu kejadian lain dari konsol browser:

```js
await fetch("/mock/handoff", { method: "POST", body: "Jahitannya sobek." });
await fetch("/mock/question", { method: "POST", body: "Ada tempat parkir?" });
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
- Persetujuan jawaban mengirim draf yang sedang dilihat admin. Server menolaknya jika yang tersimpan berbeda, misalnya karena diubah di tab lain atau data pribadinya disamarkan.
- Formulir jawaban hanya mengingat kolom yang diketik admin. Kolom lain mengikuti data terbaru dari server. Jika satu pertanyaan ditulis di dua tab, yang terakhir disimpan yang dipakai.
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
| Chrome, API tiruan              | 46 dari 46 lulus                          |
| Firefox, API tiruan             | 46 dari 46 lulus                          |
| Chrome, API asli bersama widget | 4 dari 4 lulus                            |
| axe WCAG 2.2 AA                 | Tidak ada pelanggaran di state yang diuji |
| Lebar 320 px                    | Tidak ada gulir horizontal                |

Belum diuji: Safari, ponsel fisik, dan pembaca layar.
