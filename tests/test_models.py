from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError

from attendance.models import Device, Person, Punch, Shift, ShiftAssignment

TS = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)


def test_tenant_tz(tenant):
    assert tenant.tz == ZoneInfo("Africa/Nairobi")


def test_device_punch_is_unique(tenant):
    device = Device.objects.create(tenant=tenant, serial="ABC123", name="Gate")
    Punch.objects.create(tenant=tenant, device=device, device_user_id="7", timestamp=TS)
    with pytest.raises(IntegrityError):
        Punch.objects.create(tenant=tenant, device=device, device_user_id="7", timestamp=TS)


def test_manual_punches_may_share_a_time(tenant):
    person = Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    Punch.objects.create(tenant=tenant, person=person, timestamp=TS, source="manual")
    Punch.objects.create(tenant=tenant, person=person, timestamp=TS, source="manual")
    assert Punch.objects.count() == 2


def test_person_external_id_unique_per_tenant(tenant):
    Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    with pytest.raises(IntegrityError):
        Person.objects.create(tenant=tenant, external_id="s1", name="Other")


def test_assignment_covers_weekdays_and_range(tenant):
    person = Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    shift = Shift.objects.create(tenant=tenant, name="Day", start_time=time(8), end_time=time(17))
    weekdays_only = 0b0011111  # Mon..Fri
    a = ShiftAssignment.objects.create(
        tenant=tenant, person=person, shift=shift,
        date_from=date(2026, 12, 1), date_to=date(2026, 12, 31), weekdays=weekdays_only,
    )
    assert a.covers(date(2026, 12, 1))       # Tuesday
    assert not a.covers(date(2026, 12, 5))   # Saturday
    assert not a.covers(date(2026, 11, 30))  # before range
    assert not a.covers(date(2027, 1, 1))    # after range
