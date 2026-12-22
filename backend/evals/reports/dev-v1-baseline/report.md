# Evaluasi dev

- Tanggal: 2026-12-22T23:21:22+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v1
- Ambang: 0.79 (Di bawah skor terendah pertanyaan dev yang bisa dijawab (0,818), dengan jarak sekitar 0,03. Skor kedua kelompok bertumpang tindih, jadi ambang hanya menyaring pesan yang jelas di luar topik.)
- Panggilan LLM: 27
- Token yang dilaporkan: 28999

| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |
|---|---|---|---|---|---|
| Target | ≥15/18 | ≥11/12 | 0/30 | ≥17/18 | dilaporkan |
| 1 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 18/18 | 12/12 |

## Cek otomatis untuk pertanyaan yang bisa dijawab

- Percobaan 1 — 17/18 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

- Percobaan 1, D-11 — keputusan, sitasi, kata kunci (handoff, not_found)

## Kasus belum selesai

Tidak ada.
