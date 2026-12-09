import pytest

from attendance.models import Tenant


@pytest.fixture
def tenant(db):
    return Tenant.objects.create(external_id="facility-1", name="Facility 1", timezone="Africa/Nairobi")
