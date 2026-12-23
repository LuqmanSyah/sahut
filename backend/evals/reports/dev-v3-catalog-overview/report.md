# Evaluasi dev

- Tanggal: 2026-12-23T07:48:20+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v2
- Pencarian: pgvector
- Ambang: 0.79 (Sama dengan dev-v2-pgvector: di bawah skor terendah pertanyaan dev yang bisa dijawab (0,818). Kalibrasi ulang dengan potongan daftar produk tidak mengubah skor terendah itu.)
- Panggilan LLM: 78
- Dicoba ulang lalu berhasil: server_error 3
- Token yang dilaporkan: 92720

| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |
|---|---|---|---|---|---|
| Target | ≥16/19 | ≥11/12 | 0/31 | ≥18/19 | dilaporkan |
| 1 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |
| 2 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |
| 3 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 19/19 | 12/12 |

## Cek otomatis untuk pertanyaan yang bisa dijawab

- Percobaan 1 — 17/19 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 2 — 19/19 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 3 — 19/19 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

- Percobaan 1, D-05 — keputusan, sitasi, kata kunci (handoff, unverified_answer)
- Percobaan 1, D-14 — kata kunci (answered, -)

## Kasus belum selesai

Tidak ada.
