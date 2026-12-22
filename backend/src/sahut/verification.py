import re
from collections.abc import Iterator
from decimal import Decimal

from .models import ChatMessage, LlmOutput, RetrievedChunk

_LINK = re.compile(
    r"""(?:https?://|www\.)[^\s<>"']+|(?:[\w.+-]+@)?(?:[\w-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#][^\s<>"']*)?""",
    re.I,
)
_DIGITS = "nol satu dua tiga empat lima enam tujuh delapan sembilan".split()
_WORDS = {word: i for i, word in enumerate(_DIGITS)}
_WORDS.update(sepuluh=10, sebelas=11, seratus=100, seribu=1000)
for i in range(2, 10):
    _WORDS[f"{_DIGITS[i]} belas"] = 10 + i
    _WORDS[f"{_DIGITS[i]} puluh"] = 10 * i
    for j in range(1, 10):
        _WORDS[f"{_DIGITS[i]} puluh {_DIGITS[j]}"] = 10 * i + j
_UNITS = (
    r"(?:%|(?:persen|ribu|rb|juta|jt|rupiah|hari|minggu|bulan|tahun|jam|menit|detik"
    r"|cm|mm|kg|gram|meter|sentimeter|buah|pcs|helai|kali|ukuran|lusin|pasang)\b)"
)
_HUNDREDS = {
    "seratus": 100,
    **{f"{word} ratus": i * 100 for i, word in enumerate(_DIGITS) if i >= 2},
}
_SMALL = "|".join(sorted(_WORDS, key=len, reverse=True))
_WORD_NUMBER = re.compile(
    rf"\b(?:(?P<hundreds>{'|'.join(_HUNDREDS)})(?: (?P<rest>{_SMALL}))?|(?P<small>{_SMALL}))"
    rf"\s+(?=(?:(?:sampai|hingga) (?:{_SMALL}|\d+) )?{_UNITS})"
)


def _to_digits(match: re.Match[str]) -> str:
    return str(
        _HUNDREDS.get(match["hundreds"], 0)
        + _WORDS.get(match["rest"] or match["small"], 0)
    )


_NUMBER = re.compile(
    r"(?P<currency>rp\.?\s*)?(?P<number>\d{1,2}[.:]\d{2}(?!\d)|(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?)"
    r"(?:\s*(?P<unit>%|(?:persen|ribu|rb|juta|jt|rupiah)\b))?"
)
_RANGE = re.compile(r"\s*(?:[-–—]|sampai|hingga)\s*")
type Fact = tuple[str, Decimal]


def _numbers(text: str) -> Iterator[Fact]:
    text = _WORD_NUMBER.sub(_to_digits, " ".join(text.casefold().split()))
    matches = list(_NUMBER.finditer(text))
    for i, m in enumerate(matches):
        unit = m["unit"]
        if (
            not unit
            and i + 1 < len(matches)
            and _RANGE.fullmatch(text[m.end() : matches[i + 1].start()])
        ):
            unit = matches[i + 1]["unit"]
        raw = m["number"]
        if re.fullmatch(r"\d{1,2}[.:]\d{2}", raw):
            yield "time", Decimal(raw.replace(":", "."))
            continue
        value = Decimal(raw.replace(".", "").replace(",", "."))
        if unit in ("ribu", "rb"):
            value *= 1000
        if unit in ("juta", "jt"):
            value *= 1000000
        if unit in ("%", "persen"):
            yield "percent", value
        elif m["currency"] or unit or value >= 1000:
            yield "money", value
        else:
            yield "number", value


def _links(text: str) -> set[str]:
    return {m[0].rstrip(".,!?;:)]}") for m in _LINK.finditer(text)}


def verify(
    output: LlmOutput,
    chunks: list[RetrievedChunk],
    message: str,
    history: list[ChatMessage],
) -> str | None:
    sent = {f"S{i}": c.content for i, c in enumerate(chunks[:6], 1)}
    if not output.source_ids or not set(output.source_ids) <= sent.keys():
        return "Sumber kosong atau tidak dikirim."
    cited = [sent[key] for key in output.source_ids]
    answer = output.answer or ""
    if not _links(answer) <= set().union(*map(_links, cited)):
        return "Tautan tidak ditemukan di sumber yang dikutip."
    facts = {fact for text in cited for fact in _numbers(text)}
    for text in [message, *(m.body for m in history if m.sender == "customer")]:
        facts.update(fact for fact in _numbers(text) if fact[0] in ("number", "time"))
    if not set(_numbers(answer)) <= facts:
        return "Angka atau satuannya tidak didukung sumber."
    return None
