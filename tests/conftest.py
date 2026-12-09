import pytest

from attendance.models import Tenant


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(external_id="facility-1", name="Facility 1", timezone="Africa/Nairobi")


from rest_framework.test import APIClient  # noqa: E402

from attendance.auth import generate_key  # noqa: E402


@pytest.fixture
def host_key(tenant):
    return generate_key(tenant, "host", "host")[1]


@pytest.fixture
def agent_key(tenant):
    return generate_key(tenant, "agent", "agent")[1]


@pytest.fixture
def host_client(host_key):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Api-Key {host_key}")
    return client


@pytest.fixture
def agent_client(agent_key):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Api-Key {agent_key}")
    return client
