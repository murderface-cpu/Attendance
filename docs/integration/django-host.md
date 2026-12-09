# Adding attendance to a Django project

## 1. Install and mount

```bash
pip install django-attendance
```

```python
# settings.py
INSTALLED_APPS += ["rest_framework", "django_filters", "drf_spectacular", "attendance"]

# urls.py
urlpatterns += [path("api/attendance/", include("attendance.urls"))]
```

```bash
python manage.py migrate
```

With only this, the API accepts **API keys** (`create_api_key --scope host` for your backend,
`--scope agent` for each on-site agent) and the tenant comes from the key.

## 2. Use your own users instead of host keys (optional)

To let your signed-in users call the API (e.g. from your own frontend's server), plug in your
authentication, your permission checks and a way to pick the tenant:

```python
ATTENDANCE = {
    # Your auth first; keep ApiKeyAuthentication so agents still work.
    "AUTH_CLASSES": [*REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"],
                     "attendance.auth.ApiKeyAuthentication"],
    # HostScope rejects agent keys on host endpoints; add your own role checks after it.
    "PERMISSION_CLASSES": ["attendance.permissions.HostScope", "myapp.permissions.CanManageAttendance"],
    # Which tenant: the built-in header resolver, or your own function.
    "TENANT_RESOLVER": "attendance.auth.tenant_from_header",
    "TENANT_HEADER": "X-Organisation-ID",
    "TENANT_DEFAULT_TIMEZONE": "Africa/Nairobi",
}
```

`tenant_from_header` creates the tenant on first use and **does not** check that the user
belongs to it: your permission classes must. Alternatively, write a resolver that does both:

```python
# myapp/attendance_tenant.py
from attendance.models import Tenant

def tenant_for_user(request):
    org = request.user.organisation          # however your project knows it
    tenant, _ = Tenant.objects.get_or_create(
        external_id=str(org.pk), defaults={"name": org.name, "timezone": org.timezone})
    return tenant
```
```python
ATTENDANCE = {..., "TENANT_RESOLVER": "myapp.attendance_tenant.tenant_for_user"}
```

A request authenticated with an API key always uses the key's tenant, whatever the resolver says.

## 3. Keep staff in sync

People are the app's own records, linked to yours by `external_id`. Upsert them when your staff
change, for example from a signal:

```python
from django.db.models.signals import post_save
from django.dispatch import receiver
from attendance.models import Person, Tenant

@receiver(post_save, sender=StaffMember)
def sync_attendance_person(sender, instance, **kwargs):
    tenant = Tenant.objects.get(external_id=str(instance.organisation_id))
    Person.objects.update_or_create(
        tenant=tenant, external_id=str(instance.pk),
        defaults={"name": instance.full_name, "department": instance.department_name,
                  "is_active": instance.is_active})
```
(or call `PUT people/by-external-id/{id}/` over HTTP).

## 4. OpenAPI

If you publish a schema with drf-spectacular, merge the app's enum names so they never collide
with yours:

```python
import attendance.schema
SPECTACULAR_SETTINGS["ENUM_NAME_OVERRIDES"] = {
    **SPECTACULAR_SETTINGS.get("ENUM_NAME_OVERRIDES", {}), **attendance.schema.ENUM_NAME_OVERRIDES}
```
All the app's components are named `Attendance…`.

## 5. Schedule the nightly job

```cron
30 0 * * *  cd /srv/myproject && ./venv/bin/python manage.py recompute_daily
```
(Celery beat, a Kubernetes CronJob or Windows Task Scheduler work equally well.)

## 6. Error format

The app raises normal DRF exceptions, so your `REST_FRAMEWORK["EXCEPTION_HANDLER"]` shapes its
errors like the rest of your API.

## Checklist

- [ ] `migrate` ran; `GET <mount>/me/` answers with the right tenant for a signed-in user.
- [ ] One agent key per site; agents report devices (`GET <mount>/devices/`).
- [ ] Staff synced; device users linked (`GET <mount>/device-users/?unmapped=true` is empty).
- [ ] Shifts and assignments created; `recompute_daily` scheduled.
