from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from attendance.models import ApiKey, Tenant

URL = "/attendance/me/"


def test_host_key_resolves_tenant(host_client, tenant):
    r = host_client.get(URL)
    assert r.status_code == 200
    assert r.json()["tenant"]["external_id"] == "facility-1"
    assert r.json()["caller"] == "api-key:host"


def test_missing_credentials_rejected(db):
    assert APIClient().get(URL).status_code in (401, 403)


def test_bad_key_rejected(db):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION="Api-Key att_deadbeef_nope")
    assert client.get(URL).status_code == 401


def test_agent_key_cannot_use_host_endpoints(agent_client):
    assert agent_client.get(URL).status_code == 403


def test_revoked_key_rejected(host_client):
    ApiKey.objects.update(revoked_at=timezone.now())
    assert host_client.get(URL).status_code == 401


def test_host_auth_with_tenant_header(settings, db):
    settings.ATTENDANCE = {
        "AUTH_CLASSES": ["rest_framework.authentication.SessionAuthentication", "attendance.auth.ApiKeyAuthentication"],
        "TENANT_RESOLVER": "attendance.auth.tenant_from_header",
        "TENANT_DEFAULT_TIMEZONE": "Africa/Nairobi",
    }
    client = APIClient()
    client.force_authenticate(User.objects.create(username="admin"))
    r = client.get(URL, HTTP_X_FACILITY_ID="fac-9")
    assert r.status_code == 200
    assert r.json()["tenant"]["external_id"] == "fac-9"
    assert r.json()["tenant"]["timezone"] == "Africa/Nairobi"
    assert Tenant.objects.filter(external_id="fac-9").exists()


def test_host_auth_without_tenant_is_forbidden(settings, db):
    settings.ATTENDANCE = {"TENANT_RESOLVER": "attendance.auth.tenant_from_header"}
    client = APIClient()
    client.force_authenticate(User.objects.create(username="admin"))
    assert client.get(URL).status_code == 403


def test_create_api_key_command(db):
    out = StringIO()
    call_command("create_api_key", tenant="fac-2", name="Gate agent", scope="agent",
                 tenant_name="Facility 2", timezone="Africa/Nairobi", stdout=out)
    raw = out.getvalue().strip().splitlines()[-1]
    assert raw.startswith("att_")
    tenant = Tenant.objects.get(external_id="fac-2")
    assert tenant.timezone == "Africa/Nairobi"
    assert ApiKey.objects.get(tenant=tenant).scope == "agent"
