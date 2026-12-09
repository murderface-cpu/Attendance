from datetime import timedelta

import pytest
from django.utils import timezone

from attendance.models import Device, DeviceJob, DeviceUser, Person, Punch, Tenant


@pytest.fixture
def device(tenant):
    return Device.objects.create(tenant=tenant, serial="SN1", name="Gate")


def test_people_crud_and_filters(host_client):
    r = host_client.post("/attendance/people/", {"external_id": "s1", "name": "Ann", "department": "Lab"}, format="json")
    assert r.status_code == 201, r.content
    host_client.post("/attendance/people/", {"external_id": "s2", "name": "Ben", "department": "Ward"}, format="json")
    names = [p["name"] for p in host_client.get("/attendance/people/?department=Lab").json()["results"]]
    assert names == ["Ann"]
    assert host_client.get("/attendance/people/?q=be").json()["count"] == 1


def test_people_external_id_unique(host_client):
    host_client.post("/attendance/people/", {"external_id": "s1", "name": "Ann"}, format="json")
    r = host_client.post("/attendance/people/", {"external_id": "s1", "name": "Ann"}, format="json")
    assert r.status_code == 400


def test_upsert_by_external_id(host_client):
    r = host_client.put("/attendance/people/by-external-id/s9/", {"name": "Cara", "department": "OPD"}, format="json")
    assert r.status_code == 201
    r = host_client.put("/attendance/people/by-external-id/s9/", {"name": "Cara N."}, format="json")
    assert r.status_code == 200 and r.json()["name"] == "Cara N." and r.json()["department"] == "OPD"


def test_tenant_isolation(host_client):
    other = Tenant.objects.create(external_id="other", name="Other")
    Person.objects.create(tenant=other, external_id="x", name="Hidden")
    assert host_client.get("/attendance/people/").json()["count"] == 0


def test_device_status_fields(host_client, device):
    device.last_seen_at = timezone.now()
    device.clock_offset_s = 300
    device.save()
    DeviceUser.objects.create(tenant=device.tenant, device=device, device_user_id="7")
    d = host_client.get(f"/attendance/devices/{device.id}/").json()
    assert d["is_online"] is True and d["clock_drift_warning"] is True and d["unmapped_users"] == 1
    device.last_seen_at = timezone.now() - timedelta(minutes=10)
    device.save()
    assert host_client.get(f"/attendance/devices/{device.id}/").json()["is_online"] is False


def test_mapping_device_user_backfills_punches(host_client, device, tenant):
    person = Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    du = DeviceUser.objects.create(tenant=tenant, device=device, device_user_id="7")
    Punch.objects.create(tenant=tenant, device=device, device_user_id="7",
                         timestamp=timezone.now() - timedelta(hours=1))
    assert host_client.get("/attendance/device-users/?unmapped=true").json()["count"] == 1
    r = host_client.patch(f"/attendance/device-users/{du.id}/", {"person": str(person.id)}, format="json")
    assert r.status_code == 200, r.content
    assert Punch.objects.get().person == person
    assert host_client.get("/attendance/device-users/?unmapped=true").json()["count"] == 0


def test_cannot_map_to_other_tenants_person(host_client, device, tenant):
    other = Tenant.objects.create(external_id="other", name="Other")
    stranger = Person.objects.create(tenant=other, external_id="x", name="X")
    du = DeviceUser.objects.create(tenant=tenant, device=device, device_user_id="7")
    r = host_client.patch(f"/attendance/device-users/{du.id}/", {"person": str(stranger.id)}, format="json")
    assert r.status_code == 400


def test_push_user_job_maps_person(host_client, device, tenant):
    person = Person.objects.create(tenant=tenant, external_id="s1", name="Ann")
    body = {"kind": "push_user", "payload": {"user_id": "42", "name": "Ann", "person": str(person.id)}}
    r = host_client.post(f"/attendance/devices/{device.id}/jobs/", body, format="json")
    assert r.status_code == 201, r.content
    assert DeviceJob.objects.get().payload["privilege"] == 0
    assert DeviceUser.objects.get(device=device, device_user_id="42").person == person


def test_push_user_job_requires_user_id(host_client, device):
    r = host_client.post(f"/attendance/devices/{device.id}/jobs/", {"kind": "push_user", "payload": {"name": "A"}}, format="json")
    assert r.status_code == 400
