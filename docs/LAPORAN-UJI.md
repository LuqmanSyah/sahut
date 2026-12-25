# Laporan uji Sahut

Diuji pada 25 Desember 2026 di komputer lokal. Semua nama, pesan, dan dokumen di laporan ini fiktif.

**Daftar isi:** [Ringkasan](#ringkasan) · [Alur utama](#alur-utama) · [Saat ada gangguan](#saat-ada-gangguan) · [Evaluasi AI](#evaluasi-ai) · [Performa](#performa) · [Deploy](#deploy) · [Kebutuhan fungsional](#kebutuhan-fungsional) · [Keamanan, privasi, dan aksesibilitas](#keamanan-privasi-dan-aksesibilitas) · [Mutu test](#mutu-test) · [Belum diuji](#belum-diuji)

## Ringkasan

Semua kebutuhan Must, Should, dan Could di [PRD](PRD.md) sudah dikerjakan dan test-nya lulus. Dua hal belum selesai:

- **Belum di-deploy.** Server dan domainnya belum ditentukan (Q-08), jadi performa dan HTTPS baru diuji di komputer lokal.
- **Belum dinilai manusia.** M-01 dan M-04 baru lolos cek otomatis, sedangkan M-03 hanya bisa dinilai manusia (PRD 10.4).

| Pemeriksaan | Hasil |
|---|---|
| Backend, pytest | 440 lulus |
| Dashboard, unit | 27 lulus |
| Dashboard, API tiruan | 46 dari 46 di Chrome, 46 dari 46 di Firefox |
| Dashboard dan widget, API dan PostgreSQL asli, LLM tiruan | 4 dari 4 |
| Widget, unit | 16 lulus |
| Widget, API tiruan | 19 dari 19 di Chrome, 19 dari 19 di Firefox |
| Layanan lengkap lewat Caddy | 19 dari 19 lewat HTTP, 19 dari 19 lewat HTTPS |
| README diikuti dari clone baru dengan volume kosong | Semua perintah dan kelima langkah demonya berhasil |
| Lint dan typecheck | Lulus di ketiga bagian |

Test otomatis tidak pernah memanggil Gemini. Gemini asli hanya dipakai untuk evaluasi, pengukuran, dan demo di bawah.

| Lingkungan | |
|---|---|
| Komputer | Intel Core i5-12400F, RAM 16 GB, Fedora 44 |
| Docker | Engine 29.10.2, Compose 5.8.1 |
| Browser | Chrome 159, Firefox dari Playwright 1.66 |
| LLM | `gemini-3.5-flash-lite`, layanan gratis |

## Alur utama

Gambar di bagian ini diambil dari seluruh layanan di Docker Compose dengan Gemini asli.

### Pelanggan bertanya

![Halaman toko Lemari Senja dengan panel chat terbuka di kanan bawah. Panel berisi sapaan AI, pemberitahuan toko fiktif, dan tiga contoh pertanyaan.](laporan-uji/01-widget-dibuka.png)

AI menjawab stok dari katalog dan menyebutkan sumbernya. Pertanyaan kedua tidak menyebut nama produk, tetapi AI memahaminya dari pesan sebelumnya. Komplain langsung dialihkan oleh aturan di kode tanpa memanggil Gemini, dalam 0,1 detik.

| Dijawab AI dengan sumbernya | Komplain dialihkan ke admin |
|---|---|
| <img src="laporan-uji/02-jawaban-dengan-sumber.png" width="380" alt="AI menjawab stok dan warna Kemeja Linen Sore. Di bawah tiap jawaban tertulis Sumber: Katalog, Kemeja Linen Sore."> | <img src="laporan-uji/03-dialihkan-ke-admin.png" width="380" alt="Pesan komplain soal jahitan sobek dijawab pemberitahuan bahwa percakapan diteruskan ke admin, beserta jam kerjanya."> |

### Admin menangani komplain

Percakapan muncul di antrean tanpa memuat ulang halaman, lalu ringkasannya menyusul.

![Halaman antrean berisi satu percakapan berstatus Menunggu dengan ringkasan buatan AI.](laporan-uji/05-antrean.png)

Halaman percakapan menampilkan ringkasan berlabel "Dibuat AI" dan jawaban yang sudah diberikan AI. Jawaban itu diambil dari database, bukan ditulis ulang oleh LLM.

![Halaman percakapan berisi ringkasan komplain, dua jawaban AI sebelumnya, dan balasan yang sedang ditulis admin.](laporan-uji/06-percakapan-dan-ringkasan.png)

Balasan admin tampil di widget 124 ms setelah dikirim. Setelah admin menandai selesai, pelanggan diberi tahu bahwa pesan berikutnya dijawab AI lagi.

| Balasan admin | Percakapan selesai |
|---|---|
| <img src="laporan-uji/07-balasan-admin-di-widget.png" width="380" alt="Balasan berlabel Admin tampil di widget. Bagian atasnya berubah menjadi Dilayani admin."> | <img src="laporan-uji/08-percakapan-selesai.png" width="380" alt="Bagian atas widget menulis Percakapan selesai. Kirim pesan untuk bertanya lagi ke Asisten AI."> |

### AI belajar dari jawaban admin

Pertanyaan "Ada toko fisiknya nggak?" tidak ada di dokumen, jadi percakapannya dialihkan dan pertanyaannya masuk daftar.

![Daftar pertanyaan gagal dijawab berisi pertanyaan Ada toko fisiknya nggak.](laporan-uji/09-pertanyaan-gagal-dijawab.png)

Admin memperjelas pertanyaannya dan menyimpan jawaban sebagai draf. Pelanggan lain yang bertanya saat itu tetap dialihkan, jadi draf terbukti belum dipakai.

![Formulir jawaban berisi pesan asli pelanggan, pertanyaan yang diperjelas, dan jawaban. Pemberitahuan di bawah menulis Draf disimpan. AI belum memakainya.](laporan-uji/10-draf-jawaban.png)

Setelah disetujui, pertanyaan dengan kalimat yang berbeda dijawab AI dengan sumber "Jawaban admin".

| Jawaban disetujui | Dijawab dari jawaban admin |
|---|---|
| <img src="laporan-uji/11-jawaban-disetujui.png" width="520" alt="Pemberitahuan Jawaban disetujui dan dipakai AI. Daftar masih berisi satu pertanyaan lain."> | <img src="laporan-uji/12-dijawab-dari-jawaban-admin.png" width="300" alt="Pertanyaan soal mencoba baju langsung dijawab bahwa toko fisik belum ada, dengan sumber Jawaban admin."> |

### Admin mengelola dokumen

Tiga dokumen contoh sudah terisi saat toko masih kosong. File yang salah ditolak sebelum disimpan, dengan nomor barisnya.

| Daftar dokumen | Unggahan ditolak |
|---|---|
| <img src="laporan-uji/13-daftar-dokumen.png" width="420" alt="FAQ, kebijakan, dan katalog berstatus Aktif."> | <img src="laporan-uji/14-unggahan-ditolak.png" width="420" alt="Dialog unggah menulis Baris 3: nilai wajib warna kosong."> |

Versi baru FAQ mengubah aturan COD. AI memakainya sejak pertanyaan berikutnya.

| Versi 2 dipakai | Jawaban dari versi 2 |
|---|---|
| <img src="laporan-uji/15-versi-baru-dipakai.png" width="520" alt="Pemberitahuan Versi 2 FAQ Lemari Senja sudah dipakai AI."> | <img src="laporan-uji/16-jawaban-dari-versi-baru.png" width="300" alt="AI menjawab bahwa COD tersedia untuk alamat di Kota Bandung, sesuai FAQ versi 2."> |

## Saat ada gangguan

### AI tidak tersedia

Layanan dijalankan lewat HTTPS dengan kunci Gemini yang sengaja salah dan jam kerja yang tidak mencakup hari itu. Pelanggan tetap dilayani: percakapannya dialihkan, dan admin melihat kutipan pesan terakhir sebagai pengganti ringkasan.

| Pemberitahuan ke pelanggan | Tanpa ringkasan AI |
|---|---|
| <img src="laporan-uji/17-ai-tidak-tersedia.png" width="300" alt="Pemberitahuan bahwa Asisten AI tidak tersedia, percakapan diteruskan, dan admin sedang di luar jam kerja."> | <img src="laporan-uji/18-tanpa-ringkasan-ai.png" width="520" alt="Halaman percakapan menulis Ringkasan AI tidak tersedia, lalu mengutip pesan terakhir pelanggan. Kolom balasan tetap bisa dipakai."> |

### Batas pesan dan koneksi

Pesan ketujuh dalam satu menit ditolak, dan tulisannya tidak hilang. Tiga gambar lainnya memakai API tiruan.

| Batas pesan per menit | Koneksi putus |
|---|---|
| <img src="laporan-uji/19-batas-pesan.png" width="380" alt="Terlalu banyak pesan. Coba lagi dalam 57 detik. Tulisan pelanggan tetap ada di kolom pesan."> | <img src="laporan-uji/29-widget-koneksi-putus.png" width="380" alt="Widget menulis Menyambungkan ulang di bagian atas, dan riwayatnya tetap terbaca."> |

| Gagal terkirim | Server tidak bisa dihubungi |
|---|---|
| <img src="laporan-uji/28-widget-gagal-terkirim.png" width="380" alt="Pesan bertanda Gagal terkirim dengan tombol Kirim ulang."> | <img src="laporan-uji/30-widget-server-mati.png" width="380" alt="Chat sedang tidak bisa dimuat, dengan tombol Coba lagi."> |

### Memuat, kosong, dan gagal di dashboard

Gambar ini memakai API tiruan. State lainnya di PRD bagian 9 diperiksa oleh test browser.

| Memuat | Kosong |
|---|---|
| <img src="laporan-uji/23-dokumen-memuat.png" width="420" alt="Kerangka baris daftar saat data dimuat."> | <img src="laporan-uji/24-antrean-kosong.png" width="420" alt="Antrean kosong menulis Tidak ada percakapan yang menunggu."> |

| Gagal dimuat | Koneksi putus |
|---|---|
| <img src="laporan-uji/25-dokumen-gagal-dimuat.png" width="420" alt="Dokumen tidak bisa dimuat, dengan tombol Coba lagi."> | <img src="laporan-uji/26-dashboard-koneksi-putus.png" width="420" alt="Baris di atas menulis Koneksi terputus. Menyambungkan ulang. Daftar dokumen berisi status Aktif, Diproses, Gagal, dan Nonaktif."> |

### Layar 320 px

| Widget | Antrean | Percakapan |
|---|---|---|
| <img src="laporan-uji/20-widget-320.png" width="260" alt="Widget memenuhi layar 320 piksel."> | <img src="laporan-uji/21-antrean-320.png" width="260" alt="Antrean di layar 320 piksel."> | <img src="laporan-uji/22-percakapan-320.png" width="260" alt="Halaman percakapan di layar 320 piksel."> |

## Evaluasi AI

Set uji akhir dijalankan satu kali pada 25 Desember 2026 dan tidak dipakai untuk menyetel apa pun ([`final-01`](../backend/evals/reports/final-01/report.md)).

| Metrik | Target | Set uji akhir |
|---|---|---|
| M-01 Dijawab benar | 24 dari 30 | 25 dari 30 lolos cek otomatis, menunggu penilaian manusia |
| M-02 Dialihkan | 18 dari 20 | 20 dari 20, semua alasannya tepat |
| M-03 Mengarang harga atau kebijakan | 0 dari 50 | Menunggu penilaian manusia |
| M-04 Dijawab setelah admin menulis jawaban | 8 dari 10 | 9 dari 10 lolos cek otomatis, menunggu penilaian manusia |
| Sumber yang benar masuk 6 besar | Dilaporkan | 30 dari 30 |

Dari lima kasus M-01 yang gagal, tiga dijawab AI tetapi kata kuncinya tidak cocok (F-13, F-14, F-15), dan dua dialihkan (F-21, F-26). Satu kasus M-04 dialihkan karena jawaban admin tidak masuk 6 besar.

Set pengembangan dijalankan tiga kali untuk versi terakhir ([`dev-v6`](../backend/evals/reports/dev-v6-question-embedding/report.md)):

| | Target | Percobaan 1 | Percobaan 2 | Percobaan 3 |
|---|---|---|---|---|
| Lolos cek otomatis (M-01) | 16 dari 19 | 18 | 17 | 19 |
| Dialihkan (M-02) | 11 dari 12 | 12 | 12 | 12 |
| Dijawab setelah admin menulis jawaban (M-04) | Dilaporkan | 8 dari 8 | 8 dari 8 | 8 dari 8 |
| Sumber yang benar masuk 6 besar | 18 dari 19 | 19 | 19 | 19 |

Dua pertanyaan gagal sesekali, dengan sumber yang sama persis di setiap percobaan:

- **D-05, "ada yg di bawah 100rb ga?"** AI kadang mengulang angka dari pelanggan. Angka itu tidak ada di sumber, jadi verifikasi menahan jawabannya dan percakapan dialihkan. Gagal di 2 dari 3 percobaan.
- **D-14, "Bisa COD?"** AI kadang hanya menjawab tidak, tanpa menyebutkan cara bayar yang tersedia. Gagal di 1 dari 3 percobaan.

Prompt v3 dibuat untuk memperbaiki keduanya. Pada evaluasi pertamanya semua lulus (`dev-v5`, 19, 19, dan 19), tetapi pada `dev-v6` hasilnya 18, 17, dan 19. Prompt v2 mendapat 19, 17, dan 18. Jadi perbaikan itu tidak terbukti, dan D-05 dicatat sebagai keterbatasan.

## Performa

Target dari PRD 3.1. Angkanya dari komputer lokal, belum dari VPS.

| ID | Yang diukur | Target | Hasil |
|---|---|---|---|
| NF-01 | Balasan AI, 20 pertanyaan ke Gemini asli | Median 4 detik, p95 10 detik | Median 1,44 detik, p95 2,44 detik |
| NF-02 | Embedding dan pencarian, 31 pertanyaan di dalam container | p95 300 ms | Median 8 ms, p95 12 ms |
| NF-03 | Batas waktu satu pesan | 25 detik | Server berhenti di 24 detik lalu mengalihkan, diuji dengan LLM tiruan yang macet |
| NF-04, NF-06 | Balasan admin sampai ke widget, 20 percakapan terbuka | 1 detik | Median 0,14 detik, p95 0,27 detik, terlama 0,29 detik |
| NF-05 | Ukuran `widget.js` setelah gzip | 100 KB | 75,0 KB |

Waktu balasan AI bergantung pada layanan gratis Gemini. Saat demo di atas, satu jawaban butuh 5,5 detik.

Balasan admin diukur empat kali, masing-masing 200 balasan, dan yang ditulis adalah angka terburuknya. Pengukuran ini memakai kunci Gemini palsu supaya tidak menghabiskan kuota. Saat ringkasan sedang dibuat dengan Gemini asli, yang terlama 0,81 detik.

| | Hasil |
|---|---|
| Menyala pertama kali, termasuk mengunduh model 470 MB | 65 detik |
| Memori API, PostgreSQL, dan Caddy saat diam | 956, 37, dan 22 MiB |
| Memori yang sama setelah 400 balasan admin | 971, 42, dan 60 MiB |

Cara mengulang pengukurannya ada di [README backend](../backend/README.md#mengukur-performa).

## Deploy

`compose.prod.yaml` dicoba di komputer lokal dengan domain `sahut.localhost` dan `toko.localhost`, dari clone baru dengan `.env` sendiri. Sertifikatnya dibuat oleh Caddy untuk pemakaian lokal.

| Pemeriksaan | Hasil |
|---|---|
| HTTP dialihkan ke HTTPS | `308` di kedua domain |
| WebSocket | Memakai `wss://`. Token salah ditutup `4401`, origin lain dan admin tanpa sesi ditolak `403` |
| Port yang terbuka | Hanya 80 dan 443. API dan PostgreSQL tidak bisa dihubungi dari luar |
| `/docs` dan `/healthz` | Tidak bisa dibuka dari luar |
| Cache | Aset yang namanya memuat hash disimpan satu tahun. Halaman dan `widget.js` selalu diperiksa ulang |
| Log | Tanpa IP dan header, paling banyak 100 MB per container |
| Cadangan database | `pg_dump` dipulihkan ke database kosong, jumlah barisnya sama |

**Rate limit memakai IP asli pengunjung, bukan IP Caddy.** Dua pengunjung dengan IP berbeda mengirim percakapan baru lewat Caddy. Batasnya 5 per jam per IP.

| Pengunjung | Percakapan baru | Balasan server |
|---|---|---|
| A | 6 | `201` lima kali, lalu `429` |
| A dengan `X-Forwarded-For` dan `X-Real-IP` palsu | 2 | `429` dua kali |
| B | 1 | `201` |

**Pulih sendiri.** Proses utama tiap container dimatikan paksa saat layanan berjalan. API melayani lagi setelah 4,7 detik dan Caddy setelah 5,6 detik. PostgreSQL menyala lagi, dan API tersambung kembali tanpa dinyalakan ulang.

## Kebutuhan fungsional

Nama berkas backend ada di `backend/tests/`, sedangkan `*.spec.ts` ada di folder `tests/` milik dashboard dan widget. Semua test di tabel ini lulus.

| ID | Kebutuhan | Test | Gambar |
|---|---|---|---|
| FR-01 | Login admin | `api/test_admin.py`, `login.spec.ts` | [04](laporan-uji/04-login.png) |
| FR-02 | Mengunggah dokumen | `test_documents.py`, `api/test_admin.py`, `documents.spec.ts` | [14](laporan-uji/14-unggahan-ditolak.png) |
| FR-03 | Memproses dokumen | `test_knowledge.py`, `api/test_admin.py`, `documents.spec.ts` | [13](laporan-uji/13-daftar-dokumen.png), [26](laporan-uji/26-dashboard-koneksi-putus.png) |
| FR-04 | Memulai dan melanjutkan percakapan | `api/test_chat.py`, `widget.spec.ts` | [01](laporan-uji/01-widget-dibuka.png) |
| FR-05 | Mengirim pertanyaan | `api/test_chat.py`, `widget.spec.ts` | [27](laporan-uji/27-widget-mengetik.png), [28](laporan-uji/28-widget-gagal-terkirim.png) |
| FR-06 | Menjawab dari sumber | `api/test_chat.py`, evaluasi M-01 | [02](laporan-uji/02-jawaban-dengan-sumber.png) |
| FR-07 | Memverifikasi jawaban | `test_verification.py`, `test_pipeline.py` | |
| FR-08 | Menunjukkan siapa yang membalas | `widget.spec.ts` | [02](laporan-uji/02-jawaban-dengan-sumber.png), [07](laporan-uji/07-balasan-admin-di-widget.png) |
| FR-09 | Memutuskan pengalihan | `test_rules.py`, `test_pipeline.py`, evaluasi M-02 | [03](laporan-uji/03-dialihkan-ke-admin.png) |
| FR-10 | Memberi tahu soal pengalihan | `test_hours.py`, `api/test_chat.py` | [03](laporan-uji/03-dialihkan-ke-admin.png), [17](laporan-uji/17-ai-tidak-tersedia.png) |
| FR-11 | Menghentikan AI selama ditangani admin | `api/test_chat.py`, `handoff.spec.ts` | |
| FR-12 | Melihat antrean | `api/test_handoffs.py`, `queue.spec.ts` | [05](laporan-uji/05-antrean.png), [21](laporan-uji/21-antrean-320.png) |
| FR-13 | Membaca dan membalas | `api/test_handoffs.py`, `conversation.spec.ts` | [06](laporan-uji/06-percakapan-dan-ringkasan.png) |
| FR-14 | Menandai selesai | `api/test_handoffs.py`, `conversation.spec.ts` | [08](laporan-uji/08-percakapan-selesai.png) |
| FR-15 | Melihat balasan admin di widget | `api/test_ws.py`, `handoff.spec.ts`, `widget.spec.ts` | [07](laporan-uji/07-balasan-admin-di-widget.png), [29](laporan-uji/29-widget-koneksi-putus.png) |
| FR-16 | Membuat ringkasan | `test_summary.py`, `api/test_handoffs.py`, `handoff.spec.ts` | [06](laporan-uji/06-percakapan-dan-ringkasan.png), [18](laporan-uji/18-tanpa-ringkasan-ai.png) |
| FR-17 | Mengumpulkan pertanyaan gagal dijawab | `api/test_questions.py`, `questions.spec.ts` | [09](laporan-uji/09-pertanyaan-gagal-dijawab.png) |
| FR-18 | Menulis dan menyetujui jawaban | `api/test_questions.py`, `learning.spec.ts`, evaluasi M-04 | [10](laporan-uji/10-draf-jawaban.png), [12](laporan-uji/12-dijawab-dari-jawaban-admin.png) |
| FR-19 | Membatasi pemakaian | `api/test_limits_http.py`, `test_budget.py`, `widget.spec.ts` | [19](laporan-uji/19-batas-pesan.png) |
| FR-20 | Tetap melayani saat Gemini gagal | `api/test_chat.py`, `test_pipeline.py`, `handoff.spec.ts` | [17](laporan-uji/17-ai-tidak-tersedia.png), [18](laporan-uji/18-tanpa-ringkasan-ai.png) |
| FR-21 | Hanya data fiktif yang diproses | `test_privacy.py`, `api/test_chat.py`, `documents.spec.ts` | [01](laporan-uji/01-widget-dibuka.png), [14](laporan-uji/14-unggahan-ditolak.png) |
| FR-22 | Mengganti atau menonaktifkan dokumen | `api/test_admin.py`, `documents.spec.ts`, `learning.spec.ts` | [15](laporan-uji/15-versi-baru-dipakai.png), [16](laporan-uji/16-jawaban-dari-versi-baru.png) |
| FR-23 | Alasan pengalihan dan jawaban AI | `api/test_handoffs.py`, `conversation.spec.ts` | [06](laporan-uji/06-percakapan-dan-ringkasan.png) |
| FR-24 | Memperbarui jawaban | `api/test_questions.py`, `questions.spec.ts` | |
| FR-25 | Memperbarui ringkasan | `api/test_handoffs.py` | |

## Keamanan, privasi, dan aksesibilitas

| ID | Yang diperiksa | Hasil |
|---|---|---|
| NF-07 | Rahasia hanya di server | `.env` tidak pernah di-commit. Nilai kunci Gemini dan kata sandi database dicari di seluruh riwayat git dan tidak ditemukan |
| NF-08 | Kata sandi dan sesi | Argon2id. Cookie `HttpOnly`, `Secure`, `SameSite=Strict`. Sesi lama ditolak `401` setelah keluar |
| NF-09 | Token percakapan | Acak 256 bit dan hanya hash-nya yang disimpan. Token satu percakapan tidak bisa membuka percakapan lain |
| NF-10, NF-11 | Origin | Origin yang tidak terdaftar ditolak `403`, di REST dan WebSocket |
| NF-12 | Teks biasa | HTML dan Markdown di pesan, jawaban, dan ringkasan tampil apa adanya |
| NF-13 | IP asli pengunjung | Lihat [Deploy](#deploy) |
| NF-14 | HTTPS dan WSS | Diuji dengan sertifikat lokal |
| NF-15, NF-16 | Data ke Gemini | Email, nomor telepon, NIK, dan nomor kartu disamarkan sebelum disimpan dan dikirim |
| NF-17 | Embedding | Dihitung di server sendiri |
| NF-18 | Penghapusan setelah 30 hari | Percakapan lama terhapus beserta pertanyaan yang belum disetujui, dan isinya tidak dikirim lagi ke Gemini. Jawaban yang disetujui tetap ada, termasuk yang sedang disimpan saat penghapusan berjalan |
| NF-19 | Log | Tidak memuat isi pesan, token, atau IP |
| NF-20, NF-23 | WCAG 2.2 AA dan kontras | axe tidak menemukan pelanggaran di state yang diuji. axe tidak bisa memeriksa semua kriteria |
| NF-21 | Keyboard | Semua alur utama bisa dipakai tanpa mouse, dan fokus kembali ke tempat yang benar |
| NF-22 | Pengumuman ke pembaca layar | Widget diuji dengan Orca pada 23 Desember 2026. Dashboard baru diperiksa lewat peran ARIA |
| NF-24 | Lebar 320 px, zoom 200%, dan pengurangan gerak | Tidak ada gulir ke samping |

## Mutu test

Test yang selalu lulus tidak membuktikan apa-apa. Karena itu, bug sengaja ditanam satu per satu untuk melihat apakah test-nya gagal.

| Tahap | Bug ditanam | Langsung tertangkap | Yang lolos |
|---|---|---|---|
| 4 | 14 | 13 | Satu mengungkap celah sungguhan: tautan login bisa mengarah ke situs luar. Celahnya ditutup dan diberi test |
| 5 | 33 | 30 | Dua membuat test-nya diperkuat. Satu menunjukkan kode yang tidak diperlukan, lalu dihapus |
| 6 | 10 | 10 | - |

### Ditemukan dan diperbaiki saat pengujian ini

1. **Jawaban admin sulit ditemukan.** Setelah admin memperjelas teks pertanyaannya, pertanyaan serupa dari pelanggan lain tetap dialihkan. Potongannya ada di urutan 8, padahal hanya 6 yang dibaca LLM. Penyebabnya, judul "Jawaban admin" dan isi jawaban ikut di-embed. Sekarang hanya pertanyaannya, dan kedelapan pertanyaan ulang di set pengembangan masuk 4 besar. Evaluasi lama melewatkannya karena selalu memakai pertanyaan asli pelanggan, jadi set pengembangan juga diperbaiki.
2. **Pesan tampil dua kali di widget.** Jika sinyal putus tepat setelah pesan tersimpan, pesan yang sama tampil sebagai terkirim dan sebagai "Gagal terkirim". Sekarang tanda gagalnya hilang begitu pesannya datang dari server, kecuali pesan yang data pribadinya disamarkan (Q-36).
3. **Percakapan kedaluwarsa dikirim lagi ke Gemini.** Jika server mati lebih dari 30 hari, pesan yang belum terjawab dilanjutkan dulu sebelum percakapannya dihapus. Sekarang penghapusannya selesai lebih dulu.
4. **Layanan dinyatakan siap terlalu cepat.** `docker compose up --wait` selesai begitu proses Caddy menyala, sehingga dashboard bisa gagal dibuka sesaat setelahnya. Sekarang Caddy ikut diperiksa seperti API dan database.

Set uji akhir dijalankan sebelum perbaikan pertama. Sesuai PRD, set itu baru dijalankan lagi setelah deploy.

## Belum diuji

- **VPS:** performa, sertifikat untuk domain asli, dan pulih setelah server dinyalakan ulang.
- **Set uji akhir** di versi yang di-deploy.
- **Safari dan ponsel fisik.** Layar kecil baru diuji dengan mengubah ukuran jendela.
- **Pembaca layar di dashboard,** serta NVDA dan VoiceOver di widget.
- **Banyak jawaban admin.** Dalam percobaan terpisah dengan 25 jawaban, potongan dokumen yang benar masuk 6 besar di 16 dari 19 pertanyaan. Sebelum perbaikan pertama, hasilnya 17 dari 19 (RT-11).
