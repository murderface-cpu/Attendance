from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

from attendance.engine import (
    ABSENT, EARLY_LEAVE, INCOMPLETE, LATE, OFF, ON_DUTY, PRESENT, SCHEDULED,
    PunchIn, Rules, compute, day_bounds, shift_window,
)

TZ = ZoneInfo("Africa/Nairobi")
DAY = date(2026, 12, 1)


def at(h, m=0, days=0):
    return datetime.combine(DAY + timedelta(days=days), time(h, m), tzinfo=TZ)


DAY_SHIFT = shift_window(DAY, time(8), time(17), TZ, break_min=60, grace_late_min=10, grace_early_min=10)
NIGHT_SHIFT = shift_window(DAY, time(20), time(8), TZ, break_min=60)
RULES = Rules()
TOMORROW = at(12, days=1)


def p(*moments, kind="unknown"):
    return [PunchIn(m, kind) for m in moments]


CASES = [
    # name, window, punches, now, expected fields
    ("present with overtime", DAY_SHIFT, p(at(7, 55), at(17, 5)), TOMORROW,
     dict(status=PRESENT, worked_min=490, late_min=0, early_leave_min=0, overtime_min=10)),
    ("late within grace is present", DAY_SHIFT, p(at(8, 9), at(17)), TOMORROW,
     dict(status=PRESENT, late_min=0, worked_min=471, overtime_min=0)),
    ("late beyond grace counts from shift start", DAY_SHIFT, p(at(8, 15), at(17)), TOMORROW,
     dict(status=LATE, late_min=15)),
    ("early leave", DAY_SHIFT, p(at(7, 58), at(16, 30)), TOMORROW,
     dict(status=EARLY_LEAVE, early_leave_min=30)),
    ("early within grace is present", DAY_SHIFT, p(at(7, 58), at(16, 55)), TOMORROW,
     dict(status=PRESENT, early_leave_min=0)),
    ("single punch after window closed", DAY_SHIFT, p(at(7, 58)), TOMORROW,
     dict(status=INCOMPLETE, last_out=None)),
    ("single punch during shift", DAY_SHIFT, p(at(7, 58)), at(12),
     dict(status=ON_DUTY, first_in=at(7, 58))),
    ("late single punch during shift", DAY_SHIFT, p(at(8, 30)), at(12),
     dict(status=LATE, late_min=30)),
    ("two punches while shift still running", DAY_SHIFT, p(at(7, 58), at(12)), at(12, 30),
     dict(status=ON_DUTY, early_leave_min=0)),
    ("no punches after grace", DAY_SHIFT, [], at(12), dict(status=ABSENT)),
    ("no punches before shift", DAY_SHIFT, [], at(7), dict(status=SCHEDULED)),
    ("overnight shift", NIGHT_SHIFT, p(at(19, 50), at(8, 5, days=1)), at(18, days=1),
     dict(status=PRESENT, worked_min=675, overtime_min=15)),
    ("punch outside window ignored", DAY_SHIFT, p(at(2)), TOMORROW, dict(status=ABSENT)),
    ("off day with punches", None, p(at(10), at(12)), TOMORROW,
     dict(status=OFF, worked_min=120)),
    ("off day without punches", None, [], TOMORROW, dict(status=OFF, first_in=None)),
]


@pytest.mark.parametrize("name,window,punches,now,expected", CASES, ids=[c[0] for c in CASES])
def test_compute(name, window, punches, now, expected):
    result = compute(window, punches, RULES, now)
    for field, value in expected.items():
        assert getattr(result, field) == value, field


def test_trust_punch_type_uses_flags():
    punches = [PunchIn(at(7, 58), "in"), PunchIn(at(12), "out"), PunchIn(at(13), "in"), PunchIn(at(17, 2))]
    trusted = compute(DAY_SHIFT, punches, Rules(trust_punch_type=True), TOMORROW)
    assert trusted.last_out == at(12)
    assert trusted.status == EARLY_LEAVE
    default = compute(DAY_SHIFT, punches, RULES, TOMORROW)
    assert default.last_out == at(17, 2)
    assert default.status == PRESENT


def test_shift_window_overnight_and_full_day():
    assert NIGHT_SHIFT.end == at(8, days=1)
    full = shift_window(DAY, time(7), time(7), TZ)
    assert full.scheduled_min == 24 * 60


def test_day_bounds():
    start, end = day_bounds(DAY, TZ)
    assert start == at(0) and end == at(0, days=1)
