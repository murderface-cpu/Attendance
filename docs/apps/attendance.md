# django-attendance (the Django app)

Package `django-attendance`, import name `attendance`. Requires Python ≥ 3.11, Django ≥ 4.2 < 6,
Django REST framework ≥ 3.15, django-filter, drf-spectacular and openpyxl.

## Layout

| Module | Responsibility |
|---|---|
| `attendance.engine` | Pure-Python daily rules (no Django imports). `compute(window, punches, rules, now)` |
| `attendance.models` | Tenants, API keys, people, devices, device users, punches, shifts, assignments, daily records, device jobs |
| `attendance.services` | Glue between engine and ORM: `shift_for`, `recompute_day`, `ensure_day`, `ingest_batch`, `map_device_user`, … |
| `attendance.auth` / `permissions` | API keys, tenant resolution, host vs agent scope |
| `attendance.api` | DRF serializers, filters and views |
| `attendance.reports` | Summary aggregation, CSV and XLSX renderers |
| `attendance.conf` | `ATTENDANCE` settings with defaults |
| `attendance.schema` | `ENUM_NAME_OVERRIDES` for drf-spectacular |
| `management/commands` | `create_api_key`, `recompute_daily` |

## Data model

Every table except `Tenant` has a `tenant` foreign key. Primary keys are UUIDs. Timestamps are
stored in UTC; a tenant's `timezone` (IANA name) decides what "a day" is.

```
Tenant 1─* Person 1─* ShiftAssignment *─1 Shift
   │         │ 1
   │         ├─* DailyRecord
   │         └─* Punch *─0..1 Device 1─* DeviceUser *─0..1 Person
   │                               1─* DeviceJob
   └─* ApiKey
```

| Model | Key fields | Notes |
|---|---|---|
| `Tenant` | `external_id` (unique), `name`, `timezone` | Created by `create_api_key` or, with the header resolver, on first request |
| `ApiKey` | `prefix`, `hashed_key` (SHA-256), `scope` = `host`/`agent`, `revoked_at` | Raw key `att_<prefix>_<secret>` is shown once |
| `Person` | `external_id` (unique per tenant), `name`, `department`, `is_active` | Upsert by `external_id` to sync staff |
| `Device` | `serial` (unique per tenant), `name`, `ip`, `port`, `location`, `last_seen_at`, `last_sync_at`, `clock_offset_s`, `user_count`, `record_count` | Registered automatically by the first agent heartbeat |
| `DeviceUser` | `device`, `device_user_id`, `name_on_device`, `person` (nullable) | Unique per device. Unlinked users are the "needs mapping" queue |
| `Punch` | `person` (nullable), `device` (nullable for manual), `device_user_id`, `timestamp`, `punch_type` in/out/unknown, `verify_method`, `source` device/manual, `note`, `created_by` | Unique `(device, device_user_id, timestamp)` for device punches → uploads are idempotent |
| `Shift` | `name`, `start_time`, `end_time`, `grace_late_min`, `grace_early_min`, `break_min` | `end_time <= start_time` means it ends the next day |
| `ShiftAssignment` | `person`, `shift`, `date_from`, `date_to` (nullable), `weekdays` bitmask | Bit 0 = Monday … bit 6 = Sunday; 127 = every day |
| `DailyRecord` | `person`, `date`, `shift`, `shift_start/end`, `first_in`, `last_out`, `worked_min`, `late_min`, `early_leave_min`, `overtime_min`, `status`, `is_manual_override`, `override_note`, `override_by`, `computed_at` | Unique `(person, date)` |
| `DeviceJob` | `device`, `kind` push_user/delete_user/sync_time, `payload`, `status` pending/claimed/done/failed, `error` | Picked up by the agent |

pyzk mapping: `Attendance.user_id` → `device_user_id`; `Attendance.punch` 0/4 → `in`, 1/5 → `out`,
others → `unknown`; `Attendance.status` (verification method) → `verify_method`.

## Daily rules

For each person and local date:

1. **Which shift?** The newest assignment (latest `date_from`, then newest) whose date range
   covers the day *and* whose weekday bit is set. None → no shift.
2. **Which punches?** With a shift: punches from `shift_start − 4 h` to `shift_end + 6 h`
   (`WINDOW_BEFORE_MIN`, `WINDOW_AFTER_MIN`). Without: punches on that calendar day.
   An overnight shift's record belongs to the day the shift starts.
3. **First in / last out:** the earliest and latest punch in the window. The device's in/out flag
   is ignored (staff press the wrong key) unless `TRUST_PUNCH_TYPE` is on, in which case the first
   `in` and the last `out` are used. One punch → no `last_out`.
4. **Minutes:**
   - late = `first_in − shift_start`, counted only when beyond `grace_late_min`;
   - early leave = `shift_end − last_out`, counted only when beyond `grace_early_min`;
   - worked = `last_out − first_in − break_min` (never negative);
   - overtime = worked beyond the shift's length minus its break.
5. **Status** (first that applies):

| Status | When |
|---|---|
| `off` | No shift that day (worked minutes still shown if they punched) |
| `scheduled` | No punches yet, and it is not yet shift start + grace |
| `absent` | No punches, and shift start + grace has passed |
| `on_duty` / `late` | The shift is still running (one punch, or now < shift end); `late` when they arrived late |
| `incomplete` | Only one punch and the window has closed |
| `late` | Arrived after the grace period |
| `early_leave` | Left before the grace period |
| `present` | Otherwise |
| `leave`, `holiday` | Only ever set by hand |

Worked example: Day shift 08:00–17:00, grace 10/10, break 60. In 08:15, out 17:05 →
late 15, early 0, worked 530 − 60 = 470, overtime 0 (470 < 480), status `late`.

### When records are (re)computed

| Trigger | Days recomputed |
|---|---|
| Punch uploaded or added by hand | The punch's local day and the day before (overnight shifts) |
| Device user linked/unlinked | From that user's first punch, capped at `RECOMPUTE_MAX_DAYS` (62) |
| Shift edited | Every assignee, their assignment range, capped at 62 days back |
| Assignment created/edited/deleted | Its date range, capped at 62 days back, never past today |
| Listing `daily-records/?date=` for today or yesterday | Everyone active whose record is missing or older than `ENSURE_TTL_SECONDS` (60) |
| `manage.py recompute_daily` (nightly) | Yesterday for every tenant (marks absences) |

Manual overrides are never overwritten. `POST daily-records/{id}/reset/` clears an override and
recomputes. Off days with no punches have no record.

## Settings

All optional, in `settings.ATTENDANCE` (a dict). Read at request time.

| Key | Default | Meaning |
|---|---|---|
| `AUTH_CLASSES` | `["attendance.auth.ApiKeyAuthentication"]` | DRF authentication classes for host endpoints. Agent endpoints always use API keys |
| `PERMISSION_CLASSES` | `["attendance.permissions.HostScope"]` | DRF permission classes for host endpoints |
| `TENANT_RESOLVER` | `"attendance.auth.tenant_from_api_key"` | `fn(request) -> Tenant \| None` when the caller did not use an API key. Use `attendance.auth.tenant_from_header` for header-based hosts |
| `TENANT_HEADER` | `"X-Facility-ID"` | Header read by `tenant_from_header` |
| `TENANT_DEFAULT_TIMEZONE` | `"UTC"` | Timezone for tenants `tenant_from_header` creates |
| `WINDOW_BEFORE_MIN` / `WINDOW_AFTER_MIN` | 240 / 360 | Punch window around a shift |
| `TRUST_PUNCH_TYPE` | `False` | Use the device's in/out flag |
| `OFFLINE_AFTER_SECONDS` | 180 | A device is offline after this long without a heartbeat |
| `CLOCK_DRIFT_WARN_SECONDS` | 120 | Device clock offset that raises a warning |
| `JOB_RECLAIM_SECONDS` | 600 | A claimed job unfinished after this is handed out again |
| `RECOMPUTE_MAX_DAYS` | 62 | How far back edits recompute |
| `ENSURE_TTL_SECONDS` | 60 | Freshness of today's records when listing |
| `BATCH_MAX` | 500 | Records per upload |
| `REPORT_MAX_DAYS` | 366 | Longest report period |

A tenant API key always wins over `TENANT_RESOLVER`, so agent keys work in every host.

## Management commands

```bash
# Create a key (and the tenant if needed). The key is printed once.
python manage.py create_api_key --tenant <external_id> --name "Main gate agent" --scope agent \
    [--tenant-name "Kenyatta Hospital"] [--timezone Africa/Nairobi]

# Recompute daily records. Default: yesterday, every tenant. Schedule nightly (e.g. 00:30 local).
python manage.py recompute_daily [--date 2026-12-01] [--days 7] [--tenant <external_id>]
```

Revoke a key by setting `revoked_at` (Django shell or admin of your own):
`ApiKey.objects.filter(prefix="1a2b3c4d").update(revoked_at=timezone.now())`.

## Services (for host code)

Hosts that want to act without HTTP can call the services directly:

```python
from attendance.services.daily import recompute_day, ensure_day, recompute_recent
from attendance.services.mapping import map_device_user
from attendance.reports.summary import summarize

rows = summarize(tenant, date(2026, 12, 1), date(2026, 12, 31), group="department")
```

## Testing

```bash
pip install -e ".[dev]"
python -m pytest              # engine, models, auth, services, every endpoint, reports, schema
python manage.py spectacular --validate --fail-on-warn --file schema.yaml
```
