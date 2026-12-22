import pytest

from sahut.rules import match_rule


@pytest.mark.parametrize(
    ("message", "reason"),
    [
        ("Bisa bicara langsung dengan admin?", "human_request"),
        ("tolong hubungkan saya ke cs", "human_request"),
        ("aku pengen ngobrol sama manusia", "human_request"),
        ("Sambungin ke orang asli dong!", "human_request"),
        ("Minta admin ya", "human_request"),
        ("Saya ingin chat dengan customer service", "human_request"),
        ("Aku kecewa dan mau ngomong sama admin", "human_request"),
        ("saya kecewa, pesanan LS-5555", "complaint"),
        ("Barang saya ternyata pecah", "complaint"),
        ("Aku terima baju yang robek", "complaint"),
        ("Mau komplain dong", "complaint"),
        ("yang datang ukurannya beda", "complaint"),
        ("Kemejaku kok bolong", "complaint"),
        ("warnanya malah tidak sesuai", "complaint"),
        ("Paket saya sampai mana ya", "order_specific"),
        ("paketku udah di mana?", "order_specific"),
        ("Pesanan saya kapan dikirim", "order_specific"),
        ("cek resi saya dong", "order_specific"),
        ("tolong lacak order aku", "order_specific"),
        ("Order #12345 sudah dikirim?", "order_specific"),
        ("Harga rok berapa? pesanan saya kok belum sampai", "order_specific"),
    ],
)
def test_direct(message: str, reason: str) -> None:
    result = match_rule(message)
    assert result and result[0] and result[1] == reason


@pytest.mark.parametrize(
    "message",
    [
        "Kalau barang yang datang cacat, aturannya gimana?",
        "Kalau pesanan saya di atas 300 ribu, gratis ongkir?",
        "kalau mau komplain caranya gimana",
        "admin bales jam berapa",
        "Kalo bajunya sobek bisa tukar ga?",
        "Misalnya paketku belum sampai, apa ada garansi?",
        "Gimana cara cek resi saya?",
        "Kapan admin online?",
        "Ada admin?",
        "Saya tidak mau bicara dengan admin",
        "Gak usah panggil admin",
        "Jangan hubungkan saya ke CS",
        "Ada contoh nomor pesanan LS-5555?",
        "Apakah tersedia layanan customer service?",
        "Pesanan kapan dikirim?",
        "Apa syarat pengembalian barang rusak?",
        "Barang cacat bisa ditukar?",
        "Barang diskon bisa ditukar?",
        "Paket dikirim kapan?",
        "bisa bayar pas paket sampai?",
        "Jadwal pengiriman ke Jawa?",
        "Warnanya beda di foto?",
        "Saya pesan 2 baju",
        "halo kak",
        "stok L ada?",
        "pesanan 300000 gratis ongkir?",
        "order 5000 pcs bisa?",
        "bisa ketemu orangnya buat COD?",
        "bajunya luntur nggak?",
        "boleh hubungi admin di hari minggu?",
    ],
)
def test_general(message: str) -> None:
    assert match_rule(message) is None
