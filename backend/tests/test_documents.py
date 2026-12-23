from pathlib import Path

import pytest

from sahut.documents import MAX_BYTES, DocumentTooLarge, parse_content, parse_document
from sahut.models import DocumentType

HEADER = b"nama,harga,bahan,warna,ukuran,stok,catatan\n"
ROW = b"Rok,1000,katun,hijau,M,0,"
LIST_PREFIX = "Katalog\nDaftar produk\nProduk apa saja yang ada di toko ini? "


def words(text: str) -> int:
    assert text.startswith("passage: ")
    return len(text.split())


def test_catalog(tmp_path: Path) -> None:
    path = tmp_path / "katalog-toko.csv"
    path.write_bytes(b"\xef\xbb\xbf" + HEADER + ROW + b"\n" + ROW + b'"a,b"')
    first, second, listing = parse_document(path, words)
    assert first.content.startswith("Katalog\nRok\nnama: Rok\nharga: 1000")
    assert first.content.endswith("stok: 0")
    assert second.content.endswith("catatan: a,b")
    assert first.document_type == "catalog"
    assert listing.content == LIST_PREFIX + "Rok."
    with pytest.raises(ValueError, match="Baris 2.*token"):
        parse_document(path, words, 3)


def catalog_csv(names: list[str]) -> bytes:
    return HEADER + b"\n".join(ROW.replace(b"Rok", name.encode()) for name in names)


def test_catalog_list_preserves_first_occurrence() -> None:
    names = ["B", "A", "B", "C", "A"]
    chunks = parse_content("k.csv", catalog_csv(names), "catalog", words)
    assert [chunk.heading for chunk in chunks] == [*names, "Daftar produk"]
    listing = chunks[-1]
    assert listing.document_type == "catalog"
    assert listing.document_title == "Katalog"
    assert listing.content == LIST_PREFIX + "B, A, C."


@pytest.mark.parametrize(
    ("size", "suffix"),
    [(20, "."), (21, ", dan 1 produk lainnya."), (23, ", dan 3 produk lainnya.")],
)
def test_catalog_list_name_limit(size: int, suffix: str) -> None:
    names = [f"Produk{i}" for i in range(size)]
    raw = catalog_csv([*names, names[-1]])
    chunks = parse_content("k.csv", raw, "catalog", words)
    assert len(chunks) == size + 2
    assert chunks[-1].content == LIST_PREFIX + ", ".join(names[:20]) + suffix


def test_catalog_list_token_limit() -> None:
    names = list("ABCDEFGHIJ")
    raw = catalog_csv(names)
    expected = LIST_PREFIX + "A, B, dan 8 produk lainnya."
    limit = words("passage: " + expected)
    chunks = parse_content("k.csv", raw, "catalog", words, limit)
    assert [chunk.heading for chunk in chunks] == [*names, "Daftar produk"]
    assert chunks[-1].content == expected


def test_catalog_without_room_for_list() -> None:
    names = list("ABCDEFGHIJ")
    limit = words("passage: " + LIST_PREFIX + "A, dan 9 produk lainnya.") - 1
    chunks = parse_content("k.csv", catalog_csv(names), "catalog", words, limit)
    assert [chunk.heading for chunk in chunks] == names


@pytest.mark.parametrize("kind", ["faq", "policy"])
def test_non_catalog_has_no_product_list(kind: DocumentType) -> None:
    (section,) = parse_content("toko.md", b"# Toko\n## Retur\nSyarat.", kind, words)
    assert section.content == "Toko\nRetur\nSyarat."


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


def test_upload_uses_selected_kind(tmp_path: Path) -> None:
    raw = b"# Toko\r\n## Retur\r\nSyarat retur."
    path = tmp_path / "kebijakan.md"
    path.write_bytes(raw)
    assert parse_content("FAQ.MD", raw, "policy", words) == parse_document(path, words)
    product, listing = parse_content("produk.csv", HEADER + ROW, "catalog", words)
    assert product.heading == "Rok"
    assert listing.heading == "Daftar produk"
    with pytest.raises(ValueError, match="Baris 2.*token"):
        parse_content("produk.csv", HEADER + ROW, "catalog", words, 3)


@pytest.mark.parametrize(
    ("name", "kind", "raw", "error"),
    [
        ("toko.csv", "faq", b"", "Format dokumen harus .md atau .txt"),
        ("toko.md", "catalog", b"", "Format dokumen harus .csv"),
        ("toko.txt", "policy", b"# Toko\n## Retur\n\xff", "Baris 3.*UTF-8"),
        ("toko.txt", "faq", b"# Toko\r\n## Retur\rX\x00", "Baris 3.*NUL"),
        ("toko.csv", "catalog", HEADER + ROW + b"\x00", "Baris 2.*NUL"),
    ],
)
def test_invalid_upload(name: str, kind: DocumentType, raw: bytes, error: str) -> None:
    with pytest.raises(ValueError, match=error) as exc:
        parse_content(name, raw, kind, words)
    assert type(exc.value) is ValueError


def test_upload_size_limit() -> None:
    raw = b"# Toko\n## Retur\nSyarat.".ljust(MAX_BYTES)
    assert parse_content("toko.md", raw, "faq", words)
    with pytest.raises(DocumentTooLarge, match="Baris 3.*2 MB"):
        parse_content("toko.md", raw + b"x", "faq", words)
