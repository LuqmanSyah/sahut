from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

import pytest

from sahut.config import Settings
from sahut.hours import business_hours, handoff_notice

JAKARTA = ZoneInfo("Asia/Jakarta")


@pytest.mark.parametrize(
    ("now", "is_open"),
    [
        (datetime(2026, 12, 21, 8, 59, 59, tzinfo=JAKARTA), False),
        (datetime(2026, 12, 21, 9, tzinfo=JAKARTA), True),
        (datetime(2026, 12, 26, 16, 59, 59, tzinfo=JAKARTA), True),
        (datetime(2026, 12, 26, 17, tzinfo=JAKARTA), False),
        (datetime(2026, 12, 27, 12, tzinfo=JAKARTA), False),
    ],
)
def test_open_hours(now: datetime, is_open: bool) -> None:
    hours = business_hours(Settings.model_construct(), now)
    assert hours.label == "Senin–Sabtu, pukul 09.00–17.00 WIB"
    assert hours.is_open is is_open


def test_configured_hours() -> None:
    settings = Settings.model_construct(
        business_first_day=2,
        business_last_day=5,
        business_open=time(8, 30),
        business_close=time(16, 45),
        business_timezone=ZoneInfo("Asia/Makassar"),
    )
    hours = business_hours(settings, datetime(2026, 12, 22, 0, 30, tzinfo=UTC))
    assert hours.label == "Selasa–Jumat, pukul 08.30–16.45 WITA"
    assert hours.is_open
    assert not business_hours(settings, datetime(2026, 12, 21, 4, tzinfo=UTC)).is_open


def test_handoff_notice() -> None:
    settings = Settings.model_construct()
    start = (
        "Percakapan ini saya teruskan ke admin. "
        "Admin bekerja Senin–Sabtu, pukul 09.00–17.00 WIB. "
    )
    end = "Buka lagi chat ini di browser yang sama untuk melihat balasannya."
    outside = "Saat ini admin sedang di luar jam kerja. "
    unavailable = "Asisten AI sedang tidak tersedia. "
    morning = datetime(2026, 12, 21, 10, tzinfo=JAKARTA)
    night = morning.replace(hour=20)
    assert handoff_notice(settings, "complaint", morning) == start + end
    assert handoff_notice(settings, "not_found", night) == start + outside + end
    assert (
        handoff_notice(settings, "ai_unavailable", morning) == unavailable + start + end
    )
    assert (
        handoff_notice(settings, "ai_unavailable", night)
        == unavailable + start + outside + end
    )
