# Evaluasi dev

- Tanggal: 2026-12-25T10:05:00+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v2
- Pencarian: pgvector
- Ambang: 0.79 (Sama dengan dev-v3-catalog-overview: di bawah skor terendah pertanyaan dev yang bisa dijawab (0,818). Dikalibrasi ulang pada Tahap 5 dengan hasil yang sama.)
- Panggilan LLM: 95
- Dicoba ulang lalu berhasil: server_error 8
- Token yang dilaporkan: 106624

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
- Percobaan 2 — 17/19 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 3 — 18/19 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

- Percobaan 2, D-05 — keputusan, sitasi, kata kunci (handoff, unverified_answer)
- Percobaan 2, D-14 — kata kunci (answered, -)
- Percobaan 3, D-05 — keputusan, sitasi, kata kunci (handoff, unverified_answer)

## Kasus belum selesai

Tidak ada.
