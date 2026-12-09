# Care360 integration

Care360 is the first host: the Django backend mounts the app at `/api/v1/attendance/`, and the
Next.js frontend (`Test Frontend`) adds an **Attendance** workspace. The frontend work is
[plan 4](../superpowers/plans/2026-12-09-04-care360-ui.md).

## Backend (Care360 Django)

```python
# settings.py
import attendance.schema

INSTALLED_APPS += ["django_filters", "drf_spectacular", "attendance"]   # rest_framework already there

ATTENDANCE = {
    # Keycloak/DRF auth as for every other route; API keys for the on-site agents.
    "AUTH_CLASSES": [*REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"], "attendance.auth.ApiKeyAuthentication"],
    # HostScope rejects agent keys; then Care360's own facility-membership and role checks.
    "PERMISSION_CLASSES": [
        "attendance.permissions.HostScope",
        *REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"],
        "<Care360 role permission for attendance, see below>",
    ],
    # The tenant is the facility chosen in X-Facility-ID (the frontend already sends it).
    "TENANT_RESOLVER": "attendance.auth.tenant_from_header",
    "TENANT_HEADER": "X-Facility-ID",
    "TENANT_DEFAULT_TIMEZONE": "Africa/Nairobi",
}

SPECTACULAR_SETTINGS["ENUM_NAME_OVERRIDES"] = {
    **SPECTACULAR_SETTINGS.get("ENUM_NAME_OVERRIDES", {}), **attendance.schema.ENUM_NAME_OVERRIDES}
```

```python
# urls.py, next to the other api/v1 routes
path("api/v1/attendance/", include("attendance.urls")),
```

Then `python manage.py migrate`, and schedule `python manage.py recompute_daily` nightly
(00:30 Africa/Nairobi).

### Roles (backend team to implement)

`tenant_from_header` trusts the header, so the backend's existing facility-membership check must
run for these routes (it does if it is in `DEFAULT_PERMISSION_CLASSES`; otherwise add the class the
other facility routes use). Add one permission class using the backend's role lookup for the
current facility:

| Who | Can |
|---|---|
| `FAD` facility admin | Everything: shifts, roster, devices, linking, staff import, corrections |
| `MGT` management, `MSU` medical superintendent, `DHD` department head | Read everything, download reports |
| Everyone else | Nothing |

Rule of thumb: safe methods (`GET`, `HEAD`, `OPTIONS`) for FAD/MGT/MSU/DHD; anything else FAD only.
The frontend hides actions the same way, but the API is the real check.

### Agents and keys

The tenant's `external_id` is the facility UUID. For each site:

```bash
python manage.py create_api_key --tenant <facility uuid> --tenant-name "<facility name>" \
    --timezone Africa/Nairobi --name "<site> agent" --scope agent
```
and install the [agent](../apps/agent.md) with `api_url: https://<care360-api>/api/v1/attendance`.

### Error shape

Care360's exception handler applies to these views as well, so the frontend's `ApiError`
(`code`, `message`, `fields`, `request_id`) works unchanged.

## Frontend (Care360 Next.js)

After the backend is deployed: `pnpm api:types` regenerates `lib/api/schema.d.ts` with the
`Attendance…` types.

| Screen | Route | Who | What |
|---|---|---|---|
| Today | `/attendance` | view roles | Head counts (in, late, missing punch, absent, not in yet, on leave) and everyone's day, filter by department/status |
| Daily records | `/attendance/records` | view; FAD corrects | Date range; "Correct" sets status/times with a reason; "Undo correction" |
| Punch log | `/attendance/punches` | view; FAD adds/deletes manual | Raw punches; filter by person or "not linked" |
| Shifts and roster | `/attendance/shifts` | view; FAD edits | Shifts with grace and break; assignments by weekday and dates |
| Devices | `/attendance/devices` | view; FAD manages | Online/offline, last seen, clock drift, unlinked users; "Import staff from Care360" |
| Device | `/attendance/devices/{id}` | view; FAD manages | Link each device user to staff; add staff to the device; set device clock; recent jobs |
| Reports | `/attendance/reports` | view roles | Per person or department for a period; CSV and XLSX download |

Code layout follows the other features: `features/attendance/{api,actions,access,labels,time}.ts`
and `components/`, pages under `app/(dashboard)/attendance/`. API calls run on the server only;
the CSV/XLSX download goes through `app/(dashboard)/attendance/reports/export/route.ts` so the
token never reaches the browser.

### Staff import

"Import staff from Care360" copies the facility's memberships into attendance people:
`external_id` = membership id, `name` = the user's name, `department` = their first department,
`is_active` = membership is current. Run it again after staff changes. A backend signal on
membership changes can replace the button later.

## Go-live checklist

- [ ] Backend: app installed, migrated, mounted; role permission in place; nightly job scheduled.
- [ ] Frontend: types regenerated; `pnpm typecheck && pnpm build` pass; Attendance appears for FAD.
- [ ] One agent per site, `attendance-agent check` OK, devices show Online.
- [ ] Staff imported; every device user linked (Devices page shows no "Not linked").
- [ ] Shifts created and assigned; Today shows the right people.
- [ ] Device clocks within 2 minutes (or "Set device clock" sent).
- [ ] A test month's CSV checked with HR/payroll.
