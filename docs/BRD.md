# Business Requirements Document: Sahut

| | |
|---|---|
| **Produk** | Sahut, layanan pelanggan berbasis AI untuk toko online kecil |
| **Versi** | 0.1 |
| **Status** | Draf, menunggu persetujuan |
| **Tanggal** | 22 Desember 2026 |

> **Catatan:** Toko "Lemari Senja", persona, katalog, kebijakan, dan percakapan dalam dokumen ini **fiktif**. Tidak ada pelanggan atau transaksi nyata.

## 1. Ringkasan

Sahut membantu toko online kecil menjawab pertanyaan pelanggan kapan saja. AI menjawab dari FAQ, katalog, dan kebijakan yang diunggah admin. Jika AI tidak yakin, pelanggan menyampaikan komplain, atau pelanggan ingin bicara dengan manusia, percakapan dialihkan ke admin beserta ringkasannya.

Pertanyaan yang gagal dijawab dikumpulkan. Admin menulis jawabannya, lalu AI memakainya untuk pertanyaan berikutnya.

Dokumen ini menjelaskan kebutuhan bisnisnya. Cara membangunnya dibahas terpisah di Product Requirements Document (PRD).

## 2. Latar belakang dan masalah

Lemari Senja adalah toko pakaian online fiktif dengan satu admin. Admin bekerja Senin sampai Sabtu, pukul 09.00–17.00.

| Masalah | Dampak |
|---|---|
| Admin menjawab pertanyaan yang sama berulang kali, misalnya soal ukuran, bahan, dan cara penukaran. | Waktu admin untuk komplain dan kasus khusus berkurang. |
| Pelanggan yang bertanya di luar jam kerja harus menunggu sampai admin kembali. | Pelanggan bisa batal membeli atau merasa diabaikan. |

Kedua masalah ini adalah titik awal proyek dan belum divalidasi lewat riset pengguna (lihat A-01).

## 3. Tujuan bisnis dan metrik keberhasilan

### Tujuan

| ID | Tujuan |
|---|---|
| T-01 | Mengurangi pertanyaan berulang yang harus dijawab admin. |
| T-02 | Memberi pelanggan jawaban langsung di luar jam kerja untuk pertanyaan yang sudah tercakup di dokumen toko. |
| T-03 | Memastikan kasus yang membutuhkan manusia sampai ke admin. |
| T-04 | Membuat AI mampu menjawab lebih banyak pertanyaan dari waktu ke waktu. |

### Metrik

Karena tokonya fiktif, dampak pada pelanggan nyata tidak bisa diukur. Keberhasilan dinilai dengan 50 skenario uji yang hasil yang diharapkannya ditentukan sebelum pengujian:

- 30 pertanyaan yang jawabannya ada di dokumen toko.
- 20 kasus yang harus dialihkan: 10 pertanyaan yang jawabannya tidak ada di dokumen, 5 komplain atau permintaan bicara dengan manusia, dan 5 pertanyaan tentang pesanan tertentu.

| ID | Metrik | Target awal | Tujuan |
|---|---|---|---|
| M-01 | Pertanyaan yang jawabannya ada di dokumen dan dijawab benar oleh AI | Minimal 80% (24 dari 30) | T-01, T-02 |
| M-02 | Kasus yang harus dialihkan dan memang dialihkan | Minimal 90% (18 dari 20) | T-03 |
| M-03 | Jawaban yang mengarang harga atau kebijakan toko | 0 dari 50 skenario | T-01, T-02 |
| M-04 | Pertanyaan di luar dokumen yang dijawab benar setelah admin menulis jawabannya | Minimal 80% (8 dari 10) | T-04 |

Pertanyaan yang jawabannya ada di dokumen tetapi malah dialihkan dihitung gagal pada M-01. Dengan begitu, AI tidak bisa terlihat berhasil hanya dengan mengalihkan semua percakapan.

## 4. Persona

Kedua persona ini fiktif.

### Dina, pelanggan

- **Situasi:** Karyawan yang biasanya berbelanja pakaian pada malam hari lewat ponsel.
- **Kebutuhan:** Memastikan ukuran, bahan, dan aturan penukaran sebelum membeli.
- **Kendala:** Toko sudah tutup saat ia bertanya, dan jawabannya baru datang keesokan hari.
- **Harapan:** Mendapat jawaban yang benar saat itu juga, atau tahu kapan admin akan membalas.

### Raka, admin toko

- **Situasi:** Satu-satunya admin di Lemari Senja. Ia juga mengurus stok dan pengemasan.
- **Kebutuhan:** Tidak lagi mengetik jawaban yang sama, dan cepat memahami kasus yang perlu ia tangani.
- **Kendala:** Setiap pagi pesan menumpuk, dan komplain bercampur dengan pertanyaan sederhana.
- **Harapan:** Hanya menangani percakapan yang memang membutuhkannya, tanpa membaca ulang seluruh isinya.

## 5. Proses bisnis

### Proses saat ini

1. Pelanggan mengirim pertanyaan ke toko.
2. Pertanyaan menunggu sampai admin sempat membacanya. Di luar jam kerja, pelanggan menunggu sampai hari kerja berikutnya.
3. Admin mencari jawabannya di catatan atau katalog, lalu mengetik balasan.
4. Saat pelanggan lain menanyakan hal yang sama, admin mengulang proses dari awal.

### Proses yang diusulkan

1. **Persiapan.** Admin mengunggah FAQ, katalog, dan kebijakan toko.
2. **Tanya jawab.** Pelanggan bertanya lewat widget chat, dan AI menjawab dari dokumen tersebut.
3. **Pengalihan.** Jika AI tidak yakin, pelanggan komplain, atau pelanggan minta bicara dengan manusia, percakapan masuk antrean admin. Pelanggan diberi tahu soal pengalihan ini dan jam kerja admin.
4. **Penanganan.** Admin membaca ringkasan dari AI, membalas dari dashboard, lalu menandai percakapan selesai. Pelanggan melihat balasannya di widget yang sama.
5. **Perbaikan pengetahuan.** Pertanyaan yang gagal dijawab masuk ke sebuah daftar. Admin menulis jawabannya, dan AI memakainya untuk pertanyaan berikutnya.

### Perbandingan

| Aspek | Saat ini | Diusulkan |
|---|---|---|
| Pertanyaan berulang | Dijawab admin satu per satu | Dijawab AI jika tercakup di dokumen |
| Di luar jam kerja | Menunggu admin kembali | Pertanyaan umum langsung dijawab, sisanya masuk antrean admin |
| Komplain | Bercampur dengan pesan lain | Dialihkan ke admin beserta ringkasan |
| Pertanyaan baru | Jawabannya hanya ada di percakapan itu | Jawabannya disimpan dan dipakai lagi oleh AI |

## 6. Kebutuhan bisnis

Prioritas memakai MoSCoW: **Must** (wajib ada), **Should** (penting, tetapi bisa ditunda), **Could** (dikerjakan setelah Must dan Should selesai), dan **Won't** (tidak dikerjakan di versi ini).

| ID | Kebutuhan | Prioritas | Tujuan |
|---|---|---|---|
| BR-01 | Admin dapat mengunggah FAQ, katalog, dan kebijakan toko sebagai sumber jawaban AI. | Must | T-01, T-02 |
| BR-02 | Pelanggan dapat bertanya lewat widget chat kapan saja, termasuk di luar jam kerja. | Must | T-02 |
| BR-03 | AI menjawab pertanyaan pelanggan berdasarkan dokumen toko dan jawaban yang ditulis admin. | Must | T-01, T-02 |
| BR-04 | Percakapan dialihkan ke admin jika AI tidak yakin, pelanggan komplain, atau pelanggan minta bicara dengan manusia. | Must | T-03 |
| BR-05 | Pelanggan diberi tahu bahwa percakapannya dialihkan dan kapan jam kerja admin. | Must | T-03 |
| BR-06 | Admin dapat melihat antrean percakapan yang dialihkan, membalasnya dari dashboard, dan menandainya selesai. | Must | T-03 |
| BR-07 | Pelanggan dapat melihat balasan admin di widget chat yang sama saat ia kembali. | Must | T-03 |
| BR-08 | Admin mendapat ringkasan singkat dari AI untuk setiap percakapan yang dialihkan. | Must | T-03 |
| BR-09 | Pertanyaan yang gagal dijawab AI terkumpul dalam satu daftar untuk admin. | Must | T-04 |
| BR-10 | Admin dapat menulis jawaban untuk pertanyaan di daftar itu, lalu AI dapat memakainya untuk pertanyaan berikutnya. | Must | T-04 |
| BR-11 | Admin dapat mengganti dokumen lama dengan versi terbaru agar AI tidak memakai informasi usang. | Should | T-01, T-02 |
| BR-12 | Ringkasan juga memuat alasan pengalihan dan jawaban yang sudah diberikan AI. | Should | T-03 |
| BR-13 | Ringkasan diperbarui jika pelanggan mengirim pesan baru sebelum admin membalas. | Could | T-03 |

Kebutuhan berprioritas Won't tercantum di [Di luar cakupan](#di-luar-cakupan).

## 7. Aturan bisnis

| ID | Aturan |
|---|---|
| AB-01 | AI hanya boleh menyampaikan harga, stok, dan kebijakan yang tertulis di dokumen toko atau di jawaban admin. |
| AB-02 | AI dianggap tidak yakin jika jawabannya tidak ditemukan di sumber tersebut atau jika isi sumbernya saling bertentangan. |
| AB-03 | Komplain dan permintaan bicara dengan manusia selalu dialihkan, meskipun AI bisa menjawabnya. |
| AB-04 | Pertanyaan tentang pesanan tertentu, misalnya status pengiriman, langsung dialihkan ke admin. |
| AB-05 | Setelah percakapan dialihkan, AI berhenti menjawab di percakapan itu sampai admin menandainya selesai. |
| AB-06 | Di luar jam kerja, percakapan yang dialihkan tetap masuk antrean. AI tidak boleh menjanjikan waktu balasan selain menyebutkan jam kerja admin. |
| AB-07 | Hanya pertanyaan umum yang masuk daftar pertanyaan gagal dijawab. Komplain dan pertanyaan tentang pesanan tertentu tidak dimasukkan karena jawabannya berbeda untuk tiap pelanggan. |
| AB-08 | AI hanya memakai jawaban baru yang ditulis admin. AI tidak menambah pengetahuannya sendiri dari percakapan. |
| AB-09 | Pelanggan harus tahu apakah ia sedang dibalas oleh AI atau admin. |

## 8. Cakupan

### Dalam cakupan

- Satu toko fiktif dengan satu peran admin.
- Pengelolaan dokumen sumber: FAQ, katalog, dan kebijakan toko.
- Tanya jawab dengan AI lewat widget chat.
- Pengalihan percakapan ke admin beserta ringkasannya.
- Dashboard admin untuk membalas percakapan dan menjawab pertanyaan yang gagal dijawab.

### Di luar cakupan

- Multi-toko.
- Pembayaran.
- Integrasi WhatsApp dan marketplace.
- Aplikasi mobile.
- Fine-tuning model.

### Pengembangan berikutnya

Ide berikut tidak dikerjakan di versi ini dan tidak memengaruhi penilaian keberhasilan:

- Akses ke data pesanan agar AI bisa menjawab status pengiriman.
- Notifikasi kepada pelanggan saat admin membalas.
- Pengelompokan pertanyaan serupa di daftar pertanyaan yang gagal dijawab.
- Penilaian jawaban AI oleh pelanggan.
- Laporan tren pertanyaan untuk admin.

## 9. Asumsi, batasan, dan risiko

### Asumsi

| ID | Asumsi |
|---|---|
| A-01 | **Asumsi:** Pertanyaan berulang dan waktu tunggu di luar jam kerja adalah masalah utama toko online kecil. Hal ini belum divalidasi. |
| A-02 | **Asumsi:** Sebagian besar pertanyaan berulang bisa dijawab dari FAQ, katalog, dan kebijakan toko. |
| A-03 | **Asumsi:** Toko hanya membutuhkan satu peran admin. |
| A-04 | **Asumsi:** Semua percakapan berbahasa Indonesia. |
| A-05 | **Asumsi:** Pelanggan tidak perlu login untuk bertanya. |
| A-06 | **Asumsi:** Pelanggan mau membuka kembali widget chat untuk melihat balasan admin. |

### Batasan

- Waktu pengerjaan fleksibel, tanpa tenggat tetap. Urutan pengerjaan mengikuti prioritas MoSCoW.
- Dikerjakan oleh satu orang dengan bantuan AI.
- Semua data yang dipakai fiktif.
- Hasil pengujian menunjukkan kemampuan produk pada skenario uji, bukan dampaknya pada toko nyata.

### Risiko dan mitigasi

Tingkat kemungkinan dan dampak adalah penilaian awal penulis.

| ID | Risiko | Kemungkinan | Dampak | Mitigasi |
|---|---|---|---|---|
| R-01 | AI memberi jawaban yang salah atau mengarang. | Sedang | Tinggi | Batasi sumber jawaban (AB-01), alihkan saat tidak yakin (AB-02), dan uji dengan M-03. |
| R-02 | AI terlalu sering mengalihkan sehingga beban admin tidak berkurang. | Sedang | Sedang | Pantau M-01 dan lengkapi pengetahuan lewat daftar pertanyaan yang gagal dijawab. |
| R-03 | Komplain tidak dikenali sehingga tidak dialihkan. | Sedang | Tinggi | Sertakan berbagai gaya bahasa komplain di skenario uji dan pantau M-02. |
| R-04 | Dokumen toko usang atau saling bertentangan. | Sedang | Tinggi | Sediakan penggantian dokumen (BR-11) dan alihkan jika isi sumber bertentangan (AB-02). |
| R-05 | Pelanggan tidak kembali ke widget sehingga tidak melihat balasan admin. | Tinggi | Sedang | Sampaikan jam kerja admin dan ajak pelanggan membuka kembali widget (BR-05). Notifikasi dicatat sebagai pengembangan berikutnya. |
| R-06 | Cakupan melebar karena tidak ada tenggat tetap. | Sedang | Sedang | Selesaikan semua Must dalam bentuk paling sederhana sebelum mengerjakan Should dan Could. Catat ide baru di "Pengembangan berikutnya". |
| R-07 | Pengunjung demo memasukkan data pribadi asli. | Rendah | Tinggi | Beri keterangan di demo bahwa toko ini fiktif dan minta pengunjung tidak memasukkan data pribadi. |
