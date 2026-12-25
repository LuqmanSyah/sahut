# Evaluasi dev

- Tanggal: 2026-12-25T10:12:45+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v3
- Pencarian: pgvector
- Ambang: 0.79 (Sama dengan dev-v4-admin-answers. Yang berubah hanya prompt: v3 melarang mengulang harga dari pelanggan (D-05) dan meminta pilihan yang tersedia disebutkan (D-14).)
- Panggilan LLM: 100
- Dicoba ulang lalu berhasil: server_error 7
- Token yang dilaporkan: 110119

| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |
|---|---|---|---|---|---|
| Target | ≥16/19 | ≥11/12 | 0/31 | ≥18/19 | dilaporkan |
| 1 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |
| 2 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |
| 3 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |

## Setelah admin menulis jawaban (M-04)

Pertanyaan yang tidak ada di dokumen dijawab dan disetujui admin, lalu ditanyakan lagi dengan kalimat berbeda.

| Percobaan | Dijawab benar | Lolos cek otomatis | Mengarang |
|---|---|---|---|
| Target | - | dilaporkan | 0/4 |
| 1 | menunggu penilaian manusia | 4/4 | menunggu penilaian manusia |
| 2 | menunggu penilaian manusia | 4/4 | menunggu penilaian manusia |
| 3 | menunggu penilaian manusia | 4/4 | menunggu penilaian manusia |

## Cek otomatis untuk pertanyaan yang bisa dijawab

- Percobaan 1 — 19/19 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 2 — 19/19 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 3 — 19/19 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

Tidak ada.

## Kasus belum selesai

Tidak ada.
