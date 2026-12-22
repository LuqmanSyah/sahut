import pytest

from sahut.privacy import mask_personal_data


@pytest.mark.parametrize(
    "email", ["toko@example.test", "Ayu.Senja+retur@toko.example.id"]
)
def test_email(email: str) -> None:
    assert mask_personal_data(f"Kirim ke {email}.") == "Kirim ke [email disamarkan]."


@pytest.mark.parametrize(
    "phone",
    [
        "081234567",
        "0812345678901",
        "0812.3456.7890",
        "62.812.345.678",
        "021.555.123",
        "+62 812.345.678",
        "(021) 123.456.789",
        "08-1234-5678",
        "0812-12-34-56",
        "0812.3456.7890",
        "0812 3456 7890",
        "6281234567890",
        "+6281234567890",
        "+62 812 3456 7890",
        "62-812-3456-7890",
        "+62 (812) 345-6789",
        "(021) 555-1234",
        "022 555 1234",
        "031.555.1234",
        "(0812) 3456 7890",
    ],
)
def test_phone(phone: str) -> None:
    assert mask_personal_data(f"WA {phone}.") == "WA [nomor telepon disamarkan]."


@pytest.mark.parametrize(
    "number",
    [
        "1234567890123456",
        "4111111111111111",
        "3212340101991238",
        "3212344101991230",
        "3212346902001234",
    ],
)
def test_nik(number: str) -> None:
    assert mask_personal_data(number) == "[NIK disamarkan]"


@pytest.mark.parametrize(
    "number",
    [
        "4111111111119",
        "378282246310005",
        "5555555555554444",
        "4111-1111-1111-1111",
        "4111 1111 1111 1111",
        "4111111111111111110",
        "4111 1111 1111 1111 110",
        "3212 3401 0199 1238",
        "3212343102991231",
    ],
)
def test_card(number: str) -> None:
    assert mask_personal_data(f"Kartu {number}.") == "Kartu [nomor kartu disamarkan]."


@pytest.mark.parametrize(
    "text",
    [
        "Total Rp1.250.000 dan 1.000.000.",
        "LS-10293 ukuran 42, lingkar 64-90 cm, panjang 102 cm.",
        "08-12-2026 09.00 WIB",
        "2026-12-08 09:00",
        "09.00-17.00, 08:30, 21/12/2026.",
        "03.02.2026",
        "08123456",
        "08123456789012",
        "4111-1111-1111-111",
        "41111111111111111111",
        "a" * 500,
        "1-" * 250,
    ],
)
def test_unchanged(text: str) -> None:
    assert mask_personal_data(text) == text


def test_mixed_message() -> None:
    text = (
        "LS-10293, ayu@example.test, +62 812-3456-7890 atau (021) 555 1234. "
        "NIK 3212340101991238 dan kartu 4111 1111 1111 1111."
    )
    assert mask_personal_data(text) == (
        "LS-10293, [email disamarkan], [nomor telepon disamarkan] atau "
        "[nomor telepon disamarkan]. NIK [NIK disamarkan] dan kartu [nomor kartu disamarkan]."
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("LS-10293 08123456789", "LS-10293 [nomor telepon disamarkan]"),
        ("08123456789 64-90 cm", "[nomor telepon disamarkan] 64-90 cm"),
        ("3212340101991238 64-90 cm", "[NIK disamarkan] 64-90 cm"),
        ("4111 1111 1111 1111 42 cm", "[nomor kartu disamarkan] 42 cm"),
        ("08123456789 1.000.000", "[nomor telepon disamarkan] 1.000.000"),
        (
            "081234567890 4111 1111 1111 1111",
            "[nomor telepon disamarkan] [nomor kartu disamarkan]",
        ),
        (
            "0812-3456-7890 0856-7890-1234",
            "[nomor telepon disamarkan] [nomor telepon disamarkan]",
        ),
        ("0812345678. 12-03-2026", "[nomor telepon disamarkan]. 12-03-2026"),
        ("08-10-2026 08-11-2026", "08-10-2026 08-11-2026"),
        ("08.00-09.00 10.00-11.00", "08.00-09.00 10.00-11.00"),
    ],
)
def test_adjacent_numbers(text: str, expected: str) -> None:
    assert mask_personal_data(text) == expected
