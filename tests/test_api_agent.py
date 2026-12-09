from datetime import datetime, time, timedelta

import pytest
from django.utils import timezone

from attendance.models import DailyRecord, Device, DeviceJob, DeviceUser, Person, Punch, Shift, ShiftAssignment


@pytest.fixture
def device(tenant):
    return Device.objects.create(tenant=tenant, serial="SN1", name="Gate")


def rec(user_id="7", ts="2026-12-01T08:01:00", punch=0, status=1):
    return {"user_id": user_id, "timestamp": ts, "punch": punch, "status": status}


def test_batch_creates_punches_and_unmapped_device_user(agent_client, device, tenant):
    r = agent_client.post("/attendance/punches/batch/", {"device": "SN1", "records": [rec()]}, format="json")
    assert r.status_code == 200, r.content
    assert r.json() == {"created": 1, "duplicates": 0, "unmapped": 1, "errors": []}
    p = Punch.objects.get()
    assert p.punch_type == "in" and p.verify_method == 1 and p.person is None
    assert p.timestamp == datetime(2026, 12, 1, 8, 1, tzinfo=tenant.tz)
    assert DeviceUser.objects.filter(device=device, device_user_id="7").exists()


def test_batch_is_idempotent(agent_client, device):
    body = {"device": "SN1", "records": [rec()]}
    agent_client.post("/attendance/punches/batch/", body, format="json")
    r = agent_client.post("/attendance/punches/batch/", body, format="json")
    assert r.json()["duplicates"] == 1 and Punch.objects.count() == 1


def test_batch_maps_known_user_and_recomputes(agent_client, device, tenant):
    person = Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    DeviceUser.objects.create(tenant=tenant, device=device, device_user_id="7", person=person)
    shift = Shift.objects.create(tenant=tenant, name="Day", start_time=time(8), end_time=time(17))
    ShiftAssignment.objects.create(tenant=tenant, person=person, shift=shift, date_from=datetime(2026, 1, 1).date())
    r = agent_client.post("/attendance/punches/batch/", {"device": "SN1", "records": [rec()]}, format="json")
    assert r.json()["unmapped"] == 0
    assert DailyRecord.objects.filter(person=person, date="2026-12-01").exists()


def test_batch_reports_bad_rows_and_keeps_good_ones(agent_client, device):
    r = agent_client.post("/attendance/punches/batch/",
                          {"device": "SN1", "records": [rec(), {"user_id": "8"}]}, format="json")
    body = r.json()
    assert body["created"] == 1
    assert body["errors"][0]["index"] == 1


def test_batch_unknown_device(agent_client, db):
    r = agent_client.post("/attendance/punches/batch/", {"device": "NOPE", "records": [rec()]}, format="json")
    assert r.status_code == 404


def test_batch_limit(agent_client, device, settings):
    settings.ATTENDANCE = {"BATCH_MAX": 1}
    r = agent_client.post("/attendance/punches/batch/", {"device": "SN1", "records": [rec(), rec("8")]}, format="json")
    assert r.status_code == 400


def test_host_key_cannot_upload(host_client, device):
    r = host_client.post("/attendance/punches/batch/", {"device": "SN1", "records": [rec()]}, format="json")
    assert r.status_code == 403


def test_heartbeat_registers_device_and_users(agent_client, tenant):
    now_local = timezone.now().astimezone(tenant.tz).replace(tzinfo=None, microsecond=0)
    body = {"agent_version": "0.1.0", "devices": [{
        "serial": "SN2", "name": "Ward 3", "ip": "10.0.0.5", "port": 4370, "online": True,
        "device_time": (now_local + timedelta(minutes=5)).isoformat(),
        "user_count": 1, "record_count": 10, "users": [{"user_id": "7", "name": "ANN"}],
    }]}
    r = agent_client.post("/attendance/agent/heartbeat/", body, format="json")
    assert r.status_code == 200 and r.json() == {"devices": 1}
    d = Device.objects.get(serial="SN2")
    assert d.last_seen_at is not None and 290 <= d.clock_offset_s <= 310
    assert DeviceUser.objects.get(device=d, device_user_id="7").name_on_device == "ANN"


def test_offline_heartbeat_does_not_touch_last_seen(agent_client, device):
    body = {"agent_version": "0.1.0", "devices": [{"serial": "SN1", "name": "Gate", "online": False}]}
    agent_client.post("/attendance/agent/heartbeat/", body, format="json")
    device.refresh_from_db()
    assert device.last_seen_at is None


def test_jobs_claim_and_complete(agent_client, device, tenant):
    job = DeviceJob.objects.create(tenant=tenant, device=device, kind="sync_time")
    r = agent_client.post("/attendance/agent/jobs/claim/", format="json")
    assert r.json() == [{"id": str(job.id), "device": "SN1", "kind": "sync_time", "payload": {}}]
    assert agent_client.post("/attendance/agent/jobs/claim/", format="json").json() == []
    r = agent_client.post(f"/attendance/agent/jobs/{job.id}/complete/", {"ok": False, "error": "timeout"}, format="json")
    assert r.status_code == 204
    job.refresh_from_db()
    assert job.status == "failed" and job.error == "timeout" and job.finished_at


def test_claim_filters_by_device(agent_client, device, tenant):
    other = Device.objects.create(tenant=tenant, serial="SN9", name="Other site")
    DeviceJob.objects.create(tenant=tenant, device=other, kind="sync_time")
    r = agent_client.post("/attendance/agent/jobs/claim/", {"devices": ["SN1"]}, format="json")
    assert r.json() == []
    assert DeviceJob.objects.get().status == "pending"


def test_stale_claim_is_reclaimed(agent_client, device, tenant):
    DeviceJob.objects.create(tenant=tenant, device=device, kind="sync_time", status="claimed",
                             claimed_at=timezone.now() - timedelta(hours=1))
    assert len(agent_client.post("/attendance/agent/jobs/claim/", format="json").json()) == 1
