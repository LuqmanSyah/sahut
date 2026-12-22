from sahut.limits import Limit, RateLimits


def test_sliding_window() -> None:
    now = 0.0
    limits = RateLimits(lambda: now)
    checks = [("chat:senja", Limit(2, 60))]
    assert limits.retry_after(checks) is None
    limits.record(checks)
    now = 10.1
    assert limits.retry_after(checks) is None
    limits.record(checks)
    assert limits.retry_after(checks) == 50
    now = 59.99
    assert limits.retry_after(checks) == 1
    now = 60
    assert limits.retry_after(checks) is None
    limits.record(checks)
    assert limits.retry_after(checks) == 11


def test_wait_for_all_limits() -> None:
    now = 0.0
    limits = RateLimits(lambda: now)
    minute = ("ip-minute:192.0.2.1", Limit(1, 60))
    day = ("ip-day:192.0.2.1", Limit(2, 86400))
    checks = [day, minute]
    limits.record(checks)
    assert limits.retry_after(checks) == 60
    assert limits.retry_after([day]) is None
    assert limits.retry_after([("ip-minute:192.0.2.2", minute[1])]) is None
    now = 60
    limits.record(checks)
    assert limits.retry_after(checks) == 86340
    now = 86400
    assert limits.retry_after(checks) is None
    limits.record(checks)
    assert limits.retry_after(checks) == 60
    now += 86400
    assert limits.retry_after(checks) is None
