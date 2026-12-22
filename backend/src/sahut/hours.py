from datetime import datetime

from pydantic import BaseModel

from .config import Settings
from .models import Reason

DAYS = ("Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu")


class BusinessHours(BaseModel):
    label: str
    is_open: bool


def business_hours(settings: Settings, now: datetime | None = None) -> BusinessHours:
    zone = settings.business_timezone
    local = datetime.now(zone) if now is None else now.astimezone(zone)
    first, last = settings.business_first_day, settings.business_last_day
    start, end = settings.business_open, settings.business_close
    days = DAYS[first - 1]
    if first != last:
        days += f"–{DAYS[last - 1]}"
    return BusinessHours(
        label=f"{days}, pukul {start:%H.%M}–{end:%H.%M} {local.tzname()}",
        is_open=first <= local.isoweekday() <= last and start <= local.time() < end,
    )


def handoff_notice(
    settings: Settings, reason: Reason, now: datetime | None = None
) -> str:
    hours = business_hours(settings, now)
    sentences = []
    if reason == "ai_unavailable":
        sentences.append("Asisten AI sedang tidak tersedia.")
    sentences.append("Percakapan ini saya teruskan ke admin.")
    sentences.append(f"Admin bekerja {hours.label}.")
    if not hours.is_open:
        sentences.append("Saat ini admin sedang di luar jam kerja.")
    sentences.append(
        "Buka lagi chat ini di browser yang sama untuk melihat balasannya."
    )
    return " ".join(sentences)
