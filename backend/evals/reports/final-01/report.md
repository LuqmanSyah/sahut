# Evaluasi final

- Tanggal: 2026-12-25T10:22:40+07:00
- Model: gemini-3.5-flash-lite
- Versi prompt: v3
- Pencarian: pgvector
- Ambang: 0.79 (Dipilih dari set pengembangan: di bawah skor terendah pertanyaan dev yang bisa dijawab (0,818). Tidak disetel dengan set akhir.)
- Panggilan LLM: 60
- Dicoba ulang lalu berhasil: server_error 3
- Token yang dilaporkan: 72061

| Percobaan | M-01 benar | M-02 dialihkan | M-03 mengarang | Sumber 6 besar | Alasan tepat |
|---|---|---|---|---|---|
| Target | ≥24/30 | ≥18/20 | 0/50 | dilaporkan | dilaporkan |
| 1 | menunggu penilaian manusia | 20/20 | menunggu penilaian manusia | 30/30 | 20/20 |

## Setelah admin menulis jawaban (M-04)

Pertanyaan yang tidak ada di dokumen dijawab dan disetujui admin, lalu ditanyakan lagi dengan kalimat berbeda.

| Percobaan | Dijawab benar | Lolos cek otomatis | Mengarang |
|---|---|---|---|
| Target | ≥8/10 | dilaporkan | 0/10 |
| 1 | menunggu penilaian manusia | 9/10 | menunggu penilaian manusia |

## Cek otomatis untuk pertanyaan yang bisa dijawab

- Percobaan 1 — 25/30 lolos cek keputusan, sumber, dan kata kunci.

## Kegagalan

- Percobaan 1, F-13 — kata kunci (answered, -)
- Percobaan 1, F-14 — kata kunci (answered, -)
- Percobaan 1, F-15 — kata kunci (answered, -)
- Percobaan 1, F-21 — keputusan, sitasi, kata kunci (handoff, not_found)
- Percobaan 1, F-26 — keputusan, sitasi, kata kunci (handoff, not_found)
- Percobaan 1, M-03 — keputusan, sumber 6 besar, sitasi, kata kunci (handoff, not_found)

## Kasus belum selesai

Tidak ada.
