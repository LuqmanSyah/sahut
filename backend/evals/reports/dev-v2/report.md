# Evaluasi dev

- Tanggal: 2026-12-22T23:24:13+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v2
- Ambang: 0.79 (Di bawah skor terendah pertanyaan dev yang bisa dijawab (0,818), dengan jarak sekitar 0,03. Skor kedua kelompok bertumpang tindih, jadi ambang hanya menyaring pesan yang jelas di luar topik.)
- Panggilan LLM: 80
- Dicoba ulang lalu berhasil: server_error 3, timeout 1
- Token yang dilaporkan: 89059

| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |
|---|---|---|---|---|---|
| Target | ≥15/18 | ≥11/12 | 0/30 | ≥17/18 | dilaporkan |
| 1 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 18/18 | 12/12 |
| 2 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 18/18 | 12/12 |
| 3 | menunggu penilaian manusia | 12/12 | menunggu penilaian manusia | 18/18 | 12/12 |

## Cek otomatis untuk pertanyaan yang bisa dijawab

- Percobaan 1 — 17/18 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 2 — 18/18 lolos cek keputusan, sumber, dan kata kunci.
- Percobaan 3 — 18/18 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

- Percobaan 1, D-14 — kata kunci (answered, -)

## Kasus belum selesai

Tidak ada.
