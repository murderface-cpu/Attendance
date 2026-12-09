from datetime import date, datetime, time, timedelta

import pytest
from freezegun import freeze_time

from attendance.models import DailyRecord, Device, Person, Punch, Shift, ShiftAssignment


@pytest.fixture
def person(tenant):
    return Person.objects.create(tenant=tenant, external_id="s1", name="Ann")


@pytest.fixture
def shift(tenant):
    return Shift.objects.create(tenant=tenant, name="Day", start_time=time(8), end_time=time(17), grace_late_min=5)


def local(tenant, d, h, m=0):
    return datetime.combine(d, time(h, m), tzinfo=tenant.tz)


@freeze_time("2026-12-02 12:00:00")
def test_manual_punch_recomputes(host_client, tenant, person, shift):
    ShiftAssignment.objects.create(tenant=tenant, person=person, shift=shift, date_from=date(2026, 11, 1))
    for h in (8, 17):
        r = host_client.post("/attendance/punches/", {
            "person": str(person.id), "timestamp": local(tenant, date(2026, 12, 1), h).isoformat(),
            "note": "forgot card"}, format="json")
        assert r.status_code == 201, r.content
    assert r.json()["source"] == "manual" and r.json()["created_by"] == "api-key:host"
    assert DailyRecord.objects.get(person=person, date=date(2026, 12, 1)).status == "present"


def test_punch_filters_by_local_date(host_client, tenant, person):
    Punch.objects.create(tenant=tenant, person=person, timestamp=local(tenant, date(2026, 12, 1), 0, 30), source="manual")
    Punch.objects.create(tenant=tenant, person=person, timestamp=local(tenant, date(2026, 12, 2), 9), source="manual")
    r = host_client.get("/attendance/punches/?date_from=2026-12-01&date_to=2026-12-01")
    assert r.json()["count"] == 1


def test_device_punch_cannot_be_deleted(host_client, tenant, person):
    device = Device.objects.create(tenant=tenant, serial="SN1", name="Gate")
    p = Punch.objects.create(tenant=tenant, person=person, device=device, device_user_id="7",
                             timestamp=local(tenant, date(2026, 12, 1), 8))
    assert host_client.delete(f"/attendance/punches/{p.id}/").status_code == 400
    m = Punch.objects.create(tenant=tenant, person=person, timestamp=local(tenant, date(2026, 12, 1), 9), source="manual")
    assert host_client.delete(f"/attendance/punches/{m.id}/").status_code == 204


def test_shift_crud_and_protected_delete(host_client, tenant, person):
    r = host_client.post("/attendance/shifts/", {"name": "Night", "start_time": "20:00", "end_time": "08:00",
                                                 "break_min": 30}, format="json")
    assert r.status_code == 201, r.content
    shift_id = r.json()["id"]
    assert r.json()["is_overnight"] is True
    ShiftAssignment.objects.create(tenant=tenant, person=person, shift_id=shift_id, date_from=date(2026, 12, 1))
    assert host_client.delete(f"/attendance/shifts/{shift_id}/").status_code == 400


@freeze_time("2026-12-02 12:00:00")
def test_assignment_create_recomputes_range(host_client, tenant, person, shift):
    Punch.objects.create(tenant=tenant, person=person, timestamp=local(tenant, date(2026, 12, 1), 8, 30), source="manual")
    r = host_client.post("/attendance/shift-assignments/", {
        "person": str(person.id), "shift": str(shift.id), "date_from": "2026-12-01", "date_to": "2026-12-01"},
        format="json")
    assert r.status_code == 201, r.content
    assert r.json()["shift_name"] == "Day"
    assert DailyRecord.objects.get(person=person, date=date(2026, 12, 1)).status == "incomplete"


def test_assignment_validation(host_client, person, shift):
    r = host_client.post("/attendance/shift-assignments/", {
        "person": str(person.id), "shift": str(shift.id), "date_from": "2026-12-05", "date_to": "2026-12-01"},
        format="json")
    assert r.status_code == 400
    r = host_client.post("/attendance/shift-assignments/", {
        "person": str(person.id), "shift": str(shift.id), "date_from": "2026-12-01", "weekdays": 0}, format="json")
    assert r.status_code == 400


def test_assignment_active_on_filter(host_client, tenant, person, shift):
    ShiftAssignment.objects.create(tenant=tenant, person=person, shift=shift, date_from=date(2026, 1, 1),
                                   date_to=date(2026, 6, 30))
    assert host_client.get("/attendance/shift-assignments/?active_on=2026-12-01").json()["count"] == 0
    assert host_client.get("/attendance/shift-assignments/?active_on=2026-03-01").json()["count"] == 1
