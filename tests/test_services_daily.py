from datetime import date, datetime, time, timedelta

import pytest
from freezegun import freeze_time

from attendance.models import DailyRecord, Person, Punch, Shift, ShiftAssignment
from attendance.services.assignments import shift_for
from attendance.services.daily import ensure_day, recompute_day, recompute_for_punches

DAY = date(2026, 12, 1)  # Tuesday


@pytest.fixture
def person(tenant):
    return Person.objects.create(tenant=tenant, external_id="s1", name="Ann", department="Lab")


@pytest.fixture
def day_shift(tenant):
    return Shift.objects.create(tenant=tenant, name="Day", start_time=time(8), end_time=time(17),
                                grace_late_min=10, break_min=60)


@pytest.fixture
def night_shift(tenant):
    return Shift.objects.create(tenant=tenant, name="Night", start_time=time(20), end_time=time(8))


def local(tenant, day, h, m=0):
    return datetime.combine(day, time(h, m), tzinfo=tenant.tz)


def punch(tenant, person, ts):
    return Punch.objects.create(tenant=tenant, person=person, timestamp=ts, source="manual")


def assign(tenant, person, shift, date_from=DAY, weekdays=127):
    return ShiftAssignment.objects.create(tenant=tenant, person=person, shift=shift,
                                          date_from=date_from, weekdays=weekdays)


def test_shift_for_latest_covering_assignment_wins(tenant, person, day_shift, night_shift):
    assign(tenant, person, day_shift, date_from=DAY - timedelta(days=30))
    assign(tenant, person, night_shift, date_from=DAY, weekdays=0b0000001)  # Mondays only
    assert shift_for(person, DAY) == day_shift                      # Tuesday: night assignment skips it
    assert shift_for(person, DAY + timedelta(days=6)) == night_shift  # Monday
    assert shift_for(person, DAY - timedelta(days=31)) is None


@freeze_time("2026-12-02 12:00:00")
def test_recompute_day_creates_record(tenant, person, day_shift):
    assign(tenant, person, day_shift)
    punch(tenant, person, local(tenant, DAY, 8, 20))
    punch(tenant, person, local(tenant, DAY, 17, 0))
    record = recompute_day(person, DAY)
    assert record.status == "late"
    assert record.late_min == 20
    assert record.shift == day_shift
    assert record.worked_min == 460  # 08:20→17:00 is 520 min, minus 60 break


@freeze_time("2026-12-02 12:00:00")
def test_manual_override_is_kept(tenant, person, day_shift):
    assign(tenant, person, day_shift)
    DailyRecord.objects.create(tenant=tenant, person=person, date=DAY, status="leave", is_manual_override=True)
    assert recompute_day(person, DAY).status == "leave"


@freeze_time("2026-12-02 12:00:00")
def test_off_day_without_punches_has_no_record(tenant, person):
    DailyRecord.objects.create(tenant=tenant, person=person, date=DAY, status="absent")
    assert recompute_day(person, DAY) is None
    assert not DailyRecord.objects.exists()


@freeze_time("2026-12-03 12:00:00")
def test_overnight_punch_recomputes_previous_day(tenant, person, night_shift):
    assign(tenant, person, night_shift)
    p1 = punch(tenant, person, local(tenant, DAY, 19, 55))
    p2 = punch(tenant, person, local(tenant, DAY + timedelta(days=1), 8, 2))
    recompute_for_punches([p1, p2])
    record = DailyRecord.objects.get(person=person, date=DAY)
    assert record.status == "present"
    assert record.last_out == p2.timestamp


def test_ensure_day_respects_ttl(tenant, person, day_shift):
    assign(tenant, person, day_shift)
    with freeze_time(local(tenant, DAY, 7)):
        ensure_day(tenant, DAY)
        assert DailyRecord.objects.get(person=person).status == "scheduled"
    with freeze_time(local(tenant, DAY, 7) + timedelta(seconds=30)):
        ensure_day(tenant, DAY, now=local(tenant, DAY, 12))
        assert DailyRecord.objects.get(person=person).status == "scheduled"   # within TTL
        ensure_day(tenant, DAY, now=local(tenant, DAY, 12), force=True)
        assert DailyRecord.objects.get(person=person).status == "absent"
