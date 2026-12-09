from datetime import date, datetime, time
from io import StringIO

import pytest
from django.core.management import call_command
from freezegun import freeze_time

from attendance.models import DailyRecord, Person, Shift, ShiftAssignment


@pytest.fixture
def staff(tenant):
    shift = Shift.objects.create(tenant=tenant, name="Day", start_time=time(8), end_time=time(17))
    people = [Person.objects.create(tenant=tenant, external_id=f"s{i}", name=n, department=d)
              for i, (n, d) in enumerate([("Ann", "Lab"), ("Ben", "Ward")])]
    for p in people:
        ShiftAssignment.objects.create(tenant=tenant, person=p, shift=shift, date_from=date(2026, 1, 1))
    return people


@freeze_time("2026-12-01 09:00:00")  # 12:00 in Nairobi
def test_listing_today_ensures_records(host_client, staff):
    r = host_client.get("/attendance/daily-records/?date=2026-12-01")
    assert r.json()["count"] == 2
    assert {row["status"] for row in r.json()["results"]} == {"absent"}
    assert host_client.get("/attendance/daily-records/?date=2026-12-01&department=Lab").json()["count"] == 1


@freeze_time("2026-12-01 09:00:00")
def test_summary_counts_every_status(host_client, staff):
    body = host_client.get("/attendance/daily-records/summary/?date=2026-12-01").json()
    assert body["total"] == 2 and body["counts"]["absent"] == 2 and body["counts"]["present"] == 0


@freeze_time("2026-12-01 09:00:00")
def test_override_and_reset(host_client, staff):
    host_client.get("/attendance/daily-records/?date=2026-12-01")
    rec = DailyRecord.objects.get(person=staff[0])
    r = host_client.patch(f"/attendance/daily-records/{rec.id}/", {"status": "leave", "note": "Annual leave"}, format="json")
    assert r.status_code == 200, r.content
    assert r.json()["is_manual_override"] is True and r.json()["override_by"] == "api-key:host"
    host_client.get("/attendance/daily-records/?date=2026-12-01")
    rec.refresh_from_db()
    assert rec.status == "leave"
    r = host_client.post(f"/attendance/daily-records/{rec.id}/reset/")
    assert r.status_code == 200 and r.json()["status"] == "absent" and r.json()["is_manual_override"] is False


@freeze_time("2026-12-01 09:00:00")
def test_override_with_times_recomputes_worked(host_client, staff, tenant):
    host_client.get("/attendance/daily-records/?date=2026-12-01")
    rec = DailyRecord.objects.get(person=staff[0])
    body = {"status": "present", "first_in": datetime(2026, 12, 1, 8, tzinfo=tenant.tz).isoformat(),
            "last_out": datetime(2026, 12, 1, 16, tzinfo=tenant.tz).isoformat(), "note": "Card failed"}
    r = host_client.patch(f"/attendance/daily-records/{rec.id}/", body, format="json")
    assert r.json()["worked_min"] == 480


def test_override_rejects_unknown_status(host_client, staff, tenant):
    rec = DailyRecord.objects.create(tenant=tenant, person=staff[0], date=date(2026, 12, 1), status="absent")
    r = host_client.patch(f"/attendance/daily-records/{rec.id}/", {"status": "nope"}, format="json")
    assert r.status_code == 400


@freeze_time("2026-12-02 09:00:00")
def test_recompute_daily_command_marks_yesterday(staff):
    out = StringIO()
    call_command("recompute_daily", stdout=out)
    assert DailyRecord.objects.filter(date=date(2026, 12, 1), status="absent").count() == 2
    assert "facility-1" in out.getvalue()
