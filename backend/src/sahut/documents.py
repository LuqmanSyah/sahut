import csv
import io
import re
from collections.abc import Callable, Iterator
from pathlib import Path

from .models import Chunk, DocumentType

MAX_BYTES = 2 * 1024 * 1024
MAX_CATALOG_NAMES = 20
REQUIRED = ("nama", "harga", "bahan", "warna", "ukuran", "stok")
PREFIXES: dict[str, DocumentType] = {
    "faq": "faq",
    "kebijakan": "policy",
    "katalog": "catalog",
}
type Counter = Callable[[str], int]


class DocumentTooLarge(ValueError):
    pass


def _catalog(text: str, count: Counter, limit: int) -> Iterator[Chunk]:
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    names: list[str] = []
    try:
        columns = [key.strip().lower() for key in next(reader, [])]
        missing = [key for key in REQUIRED if key not in columns]
        if missing:
            raise ValueError(f"Baris 1: kolom wajib tidak ada: {', '.join(missing)}.")
        if not all(columns) or len(columns) != len(set(columns)):
            raise ValueError("Baris 1: nama kolom kosong atau berulang.")
        for row in reader:
            line = reader.line_num
            if len(row) != len(columns):
                raise ValueError(
                    f"Baris {line}: jumlah kolom tidak sesuai, seharusnya {len(columns)}."
                )
            product = dict(zip(columns, (value.strip() for value in row), strict=True))
            for key in REQUIRED:
                if not product[key]:
                    raise ValueError(f"Baris {line}: nilai wajib {key} kosong.")
            name = product["nama"]
            names.append(name)
            body = "\n".join(f"{k}: {v}" for k, v in product.items() if v)
            content = f"Katalog\n{name}\n{body}"
            if count("passage: " + content) > limit:
                raise ValueError(f"Baris {line}: produk melebihi {limit} token.")
            yield Chunk(
                document_type="catalog",
                document_title="Katalog",
                heading=name,
                content=content,
            )
    except csv.Error as exc:
        raise ValueError(f"Baris {reader.line_num}: format CSV tidak valid.") from exc
    if reader.line_num < 2:
        raise ValueError("Baris 2: katalog belum berisi produk.")

    names = list(dict.fromkeys(names))
    for size in range(min(len(names), MAX_CATALOG_NAMES), 0, -1):
        remaining = len(names) - size
        products = ", ".join(names[:size])
        if remaining:
            products += f", dan {remaining} produk lainnya"
        content = (
            f"Katalog\nDaftar produk\nProduk apa saja yang ada di toko ini? {products}."
        )
        if count("passage: " + content) <= limit:
            yield Chunk(
                document_type="catalog",
                document_title="Katalog",
                heading="Daftar produk",
                content=content,
            )
            break


def _split_long(text: str, fits: Callable[[str], bool]) -> Iterator[str]:
    start = 0
    while start < len(text):
        low, high = start, start + 1
        while high < len(text) and fits(text[start:high]):
            low, high = high, start + 2 * (high - start)
        high = min(high, len(text))
        while low < high:
            mid = (low + high + 1) // 2
            if fits(text[start:mid]):
                low = mid
            else:
                high = mid - 1
        if low == start:
            raise ValueError("Judul dan isi melebihi batas token.")
        end = low
        if end < len(text) and not text[end].isspace():
            space = text.rfind(" ", start, end)
            if space > start:
                end = space
        yield text[start:end]
        start = end
        while start < len(text) and text[start].isspace():
            start += 1


def _parts(body: str, header: str, count: Counter, limit: int) -> Iterator[str]:
    def fits(value: str) -> bool:
        return count("passage: " + header + value) <= limit

    current: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body):
        pieces = [paragraph] if fits(paragraph) else _split_long(paragraph, fits)
        for piece in pieces:
            if current and not fits("\n\n".join([*current, piece])):
                yield header + "\n\n".join(current)
                current = current[-1:] if fits(current[-1] + "\n\n" + piece) else []
            current.append(piece)
    yield header + "\n\n".join(current)


def _sections(
    text: str, kind: DocumentType, count: Counter, limit: int
) -> Iterator[Chunk]:
    parts = re.split(r"(?m)^##[ \t]+", text.strip())
    title = re.fullmatch(r"#[ \t]+([^\n]+)", parts[0].strip())
    if not title or len(parts) == 1:
        raise ValueError("Gunakan # untuk judul dan ## untuk setiap bagian.")
    name = title[1].strip()
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        heading, body = heading.strip(), body.strip()
        if not heading or not body or re.search(r"(?m)^#\s", body):
            raise ValueError("Setiap bagian harus memiliki satu judul dan isi.")
        for content in _parts(body, f"{name}\n{heading}\n", count, limit):
            yield Chunk(
                document_type=kind,
                document_title=name,
                heading=heading,
                content=content,
            )


def document_type(path: Path) -> DocumentType:
    kind = next(
        (
            kind
            for prefix, kind in PREFIXES.items()
            if path.stem.lower().startswith(prefix)
        ),
        None,
    )
    if kind is None:
        raise ValueError("Awali nama dokumen dengan faq, kebijakan, atau katalog.")
    return kind


def document_paths(directory: Path) -> list[Path]:
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file() and not path.name.startswith(".")
    )


def parse_document(path: Path, count: Counter, limit: int = 400) -> list[Chunk]:
    kind = document_type(path)
    with path.open("rb") as file:
        return parse_content(path.name, file.read(MAX_BYTES + 1), kind, count, limit)


def parse_content(
    filename: str, raw: bytes, kind: DocumentType, count: Counter, limit: int = 400
) -> list[Chunk]:
    extensions = (".csv",) if kind == "catalog" else (".md", ".txt")
    if Path(filename).suffix.lower() not in extensions:
        raise ValueError(f"Format dokumen harus {' atau '.join(extensions)}.")
    if len(raw) > MAX_BYTES:
        line = raw.count(b"\n", 0, MAX_BYTES + 1) + 1
        raise DocumentTooLarge(f"Baris {line}: ukuran dokumen melebihi 2 MB.")
    try:
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Baris {raw[: exc.start].count(b'\n') + 1}: UTF-8 tidak valid."
        ) from exc
    if (nul := text.find("\x00")) != -1:
        line = text.count("\n", 0, nul) + 1
        raise ValueError(f"Baris {line}: karakter NUL tidak diizinkan.")
    if kind == "catalog":
        return list(_catalog(text, count, limit))
    return list(_sections(text, kind, count, limit))
