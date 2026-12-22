import re

from .models import Reason

_PERSON = r"(?:admin(?:nya)?|cs|customer service|manusia|orang(?:nya| asli| beneran)?|operator)"
_TALK = r"(?:bicara|berbicara|ngobrol|ngomong|chat|kontak|hubungi|sambung(?:kan|in)?|hubung(?:kan|in)|dihubungkan|disambungkan)"
_HUMAN = re.compile(
    rf"\b(?:(?:mau|pengen|pingin|ingin|tolong|minta)(?: langsung)? (?:{_TALK} |ke )"
    r"|(?:sambungkan|sambungin|hubungkan|hubungin|alihkan|oper)(?: saya| aku| gue)? "
    r"|^(?:bicara|ngomong|ngobrol) (?:sama|dengan) )"
    rf"(?:(?:langsung|sama|ke|dengan|pada) )*{_PERSON}\b"
    rf"|\b(?:boleh|bisa)(?: langsung)? {_TALK} (?:(?:langsung|sama|ke|dengan) )*{_PERSON}"
    r"(?: (?:langsung|sekarang|aja|dong|ya|kak|min|nggak|gak|ga))*$"
    rf"|\b(?:panggil|panggilin) {_PERSON}\b"
    rf"|\b(?:mau|minta) (?:ke )?{_PERSON}(?: langsung)?(?: dong| ya)?$"
)
_ITEM = r"(?:barang|baju|produk|paket|pesanan|kaos|celana|kemeja|dress)"
_OWNED = rf"{_ITEM}(?:nya|ku| saya| aku| gue| yang (?:saya |aku )?(?:terima|datang|dateng|sampai))"
_DAMAGE = (
    r"(?:rusak|sobek|robek|cacat|bolong|pecah|bernoda|luntur|salah kirim|tidak sesuai)"
)
_COMPLAINT = re.compile(
    r"\b(?:saya|aku|gue|gw) (?:sangat |beneran )?(?:kecewa|kesal|marah|mau protes)\b"
    r"|\b(?:kecewa (?:banget|sekali)|(?:mau|ingin) (?:komplain|komplen)|salah kirim nih)\b"
    rf"|\b{_OWNED} (?:(?:kok|malah|udah|sudah|ternyata|pas datang|sampai|dalam keadaan) )*{_DAMAGE}\b"
    rf"|\b(?:terima|menerima|dapat|dapet) {_ITEM}(?:nya)? (?:yang )?{_DAMAGE}\b"
    r"|\b(?:yang (?:datang|dateng|diterima) (?:(?:warna|ukuran)nya )?"
    r"|(?:warna|ukuran|barang|produk)nya (?:kok |ternyata |malah ))"
    r"(?:beda|berbeda|salah|tidak sesuai|nggak sesuai|gak sesuai)\b"
)
_ORDER = re.compile(
    r"\b(?:ls[- ]?\d{3,}|(?:pesanan|order|invoice|resi)(?: saya|ku| aku)? (?:(?:no|nomor) #?|#|(?!rp)[a-z]+-?)\d{4,})\b"
    r"|\b(?:paket|pesanan|order|kiriman)(?:nya|ku| saya| aku| gue| gw) "
    r"(?:kok |sekarang |udah |sudah |masih )*"
    r"(?:sampai mana|sampe mana|di ?mana|posisinya|belum (?:sampai|sampe|datang|dikirim)"
    r"|kapan (?:sampai|dikirim)|dikirim (?:belum|kapan)|statusnya)\b"
    r"|\bpaket (?:sampai|sampe) mana\b"
    r"|\b(?:cek|lacak|mana|status|di ?mana) (?:status )?"
    r"(?:paket|pesanan|order|resi|kiriman)(?:ku| saya| aku| gue| gw)\b"
)
_GENERAL = re.compile(
    r"\b(?:kalau|kalo|klo|kl|jika|misal(?:nya)?|seandainya|bila|andai|apabila"
    r"|aturan(?:nya)?|kebijakan(?:nya)?|cara(?:nya)?|prosedur(?:nya)?|syarat(?:nya)?"
    r"|(?:tidak|nggak|gak|ga) (?:mau|ingin|perlu|usah|bisa)|jangan"
    r"|biasanya|umumnya|jam berapa|contoh)\b"
)

_YES_NO = re.compile(r"\b(?:nggak|ngga|enggak|gak|ga|tidak)(?: (?:ya|kak|sih|min))*$")


def match_rule(message: str) -> tuple[str, Reason] | None:
    clauses = [
        " ".join(part.split()) for part in re.split(r"[.!?\n]+", message.casefold())
    ]
    direct = [part for part in clauses if not _GENERAL.search(part)]
    if any(_HUMAN.search(part) for part in direct):
        return "explicit_human_request", "human_request"
    if any(_COMPLAINT.search(part) and not _YES_NO.search(part) for part in direct):
        return "explicit_complaint", "complaint"
    if any(_ORDER.search(part) for part in direct):
        return "order_reference_or_status", "order_specific"
    return None
