from pathlib import Path

import pytest

from sahut.documents import MAX_BYTES, parse_document

HEADER = b"nama,harga,bahan,warna,ukuran,stok,catatan\n"
ROW = b"Rok,1000,katun,hijau,M,0,"


def words(text: str) -> int:
    assert text.startswith("passage: ")
    return len(text.split())


def test_catalog(tmp_path: Path) -> None:
    path = tmp_path / "katalog-toko.csv"
    path.write_bytes(b"\xef\xbb\xbf" + HEADER + ROW + b"\n" + ROW + b'"a,b"')
    first, second = parse_document(path, words)
    assert first.content.startswith("Katalog\nRok\nnama: Rok\nharga: 1000")
    assert first.content.endswith("stok: 0")
    assert second.content.endswith("catatan: a,b")
    assert first.document_type == "catalog"
    with pytest.raises(ValueError, match="Baris 2.*token"):
        parse_document(path, words, 3)


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (HEADER + ROW + b"\n\xff", "Baris 3.*UTF-8"),
        (b"x" * (MAX_BYTES + 1), "Baris 1.*2 MB"),
        (b"nama,harga\n", "Baris 1.*bahan"),
        (HEADER + b"Rok,,katun,hijau,M,1,", "Baris 2.*harga"),
        (HEADER + ROW + b"\na,b", "Baris 3.*jumlah kolom"),
        (HEADER + ROW + b",tambahan", "Baris 2.*jumlah kolom"),
        (HEADER + b'"belum selesai', "Baris 2.*format"),
        (HEADER, "Baris 2.*produk"),
    ],
)
def test_invalid_csv(tmp_path: Path, data: bytes, error: str) -> None:
    path = tmp_path / "katalog.csv"
    path.write_bytes(data)
    with pytest.raises(ValueError, match=error):
        parse_document(path, words)


@pytest.mark.parametrize("name", ["faq.md", "kebijakan-2.txt"])
def test_overlap_and_budget(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_text("# Toko\n## Syarat\n\nA B\n\nC D\n\nE F\n\nG H I J\n## Lainnya\nK")
    chunks = parse_document(path, words, 7)
    assert [c.content for c in chunks] == [
        "Toko\nSyarat\nA B\n\nC D",
        "Toko\nSyarat\nC D\n\nE F",
        "Toko\nSyarat\nG H I J",
        "Toko\nLainnya\nK",
    ]


def test_long_paragraph_and_impossible_header(tmp_path: Path) -> None:
    path = tmp_path / "faq.txt"
    body = "a" * 900
    path.write_text("# Toko\n## Buku\n" + body)
    chunks = parse_document(path, len)
    assert all(len("passage: " + c.content) <= 400 for c in chunks)
    assert "".join(c.content.removeprefix("Toko\nBuku\n") for c in chunks) == body
    with pytest.raises(ValueError, match="token"):
        parse_document(path, len, 10)
    path.write_text("# Toko\n## Buku\n" + "satu dua tiga empat " * 100)
    assert all(
        words("passage: " + c.content) <= 9 for c in parse_document(path, words, 9)
    )


@pytest.mark.parametrize(
    "name", ["faq.pdf", "katalog.md", "kebijakan.csv", "lain.md", "faq.md"]
)
def test_wrong_format(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_text("tanpa judul")
    with pytest.raises(ValueError):
        parse_document(path, len)
