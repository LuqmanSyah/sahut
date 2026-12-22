import re
from datetime import date

_EMAIL = re.compile(r"[\w.+%-]+@(?:[\w-]+\.)+[a-zA-Z]{2,}\b")
_PUBLIC = re.compile(
    r"\b(LS-\d+|Rp *\d{1,3}(?:\.\d{3})+|(?!62\.8)[1-9]\d?(?:\.\d{3}){2,}"
    r"|\d{1,3}(?: *- *\d{1,3})? *cm"
    r"|(?:19|20)\d{2}[-./]\d{2}[-./]\d{2}|\d{2}[-./]\d{2}[-./](?:19|20)\d{2}"
    r"|[012]\d[:.]\d{2})\b(?!\.\d)",
    re.I,
)
_NUMBER = re.compile(r"\d(?:[ -]*\d){12,18}(?!\d)")
_PHONE = re.compile(
    r"(?:\+?62[ .()-]*8|\(?0[ .()-]*[2-9][ .()-]*\d)"
    r"(?:(?:[ ()-]*|\.)\d){6,10}(?!\d)"
)


def _luhn(digits: str) -> bool:
    total = 0
    for i, digit in enumerate(reversed(digits)):
        value = int(digit)
        if i % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _nik_date(digits: str) -> bool:
    day = int(digits[6:8])
    if day > 40:
        day -= 40
    try:
        date(2000 + int(digits[10:12]), int(digits[8:10]), day)
    except ValueError:
        return False
    return True


def _mask_numbers(text: str) -> str:
    parts: list[str] = []
    end = 0
    for start in re.finditer(r"(?<!\d)[+(\d]", text):
        pos = start.start()
        if pos < end:
            continue
        if number := _NUMBER.match(text, pos):
            digits = re.sub(r"\D", "", number[0])
            nik = len(digits) == 16 and digits == number[0]
            card = _luhn(digits)
            if nik and (not card or _nik_date(digits)):
                mask = "[NIK disamarkan]"
            elif card:
                mask = "[nomor kartu disamarkan]"
            else:
                number = None
        if not number:
            number = _PHONE.match(text, pos)
            if not number:
                continue
            mask = "[nomor telepon disamarkan]"
        parts.extend((text[end:pos], mask))
        end = number.end()
    return "".join(parts) + text[end:]


def mask_personal_data(text: str) -> str:
    text = _EMAIL.sub("[email disamarkan]", text)
    parts = _PUBLIC.split(text)
    parts[::2] = [_mask_numbers(part) for part in parts[::2]]
    return "".join(parts)
