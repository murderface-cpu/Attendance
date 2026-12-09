# Attendance Module — Design

Date: 2026-12-09
Status: Approved design, pending implementation plan

## Goal

A staff attendance module fed by ZKTeco biometric devices that any system can integrate.
Care360 (Next.js frontend + Django backend) is the first host.

V1 scope: device sync and raw punch log, staff ↔ device-user mapping, shifts and daily status,
reports and export.

Out of scope for v1: leave requests/approvals, payroll, multiple in/out pairs per day,
mobile/geofenced clock-in, device push (ADMS) mode.

## Constraints

- Browsers cannot reach ZKTeco devices (TCP/UDP 4370). Devices live on facility LANs with no
  public IP, so an on-site agent polls them with `pyzk` and pushes to a central API.
- The reusable unit is a **pip-installable Django app** (`django-attendance`). Django hosts mount
  it; non-Django hosts run the bundled standalone project and use the REST API.

## Repository layout (`Desktop/attendance`)

```
src/attendance/            reusable Django app
  models.py                Tenant, Person, Device, DeviceUser, Punch, Shift,
                           ShiftAssignment, DailyRecord, DeviceJob, ApiKey
  api/                     DRF viewsets, serializers, urls; OpenAPI via drf-spectacular
  engine/                  pure-Python daily status calculator (no Django imports)
  reports/                 summaries, CSV/XLSX export
  auth.py                  API-key auth; pluggable tenant resolver
  conf.py                  ATTENDANCE settings dict with defaults
  management/commands/     recompute_daily, create_api_key
agent/                     on-site LAN agent, separate package `attendance-agent`
standalone/                minimal Django project that mounts the app (Docker)
packages/sdk/              TypeScript client generated from the OpenAPI schema
tests/
docs/
```

## Integration

- **Django host (Care360 backend):** `pip install django-attendance`, add `"attendance"` to
  `INSTALLED_APPS`, `path("attendance/", include("attendance.urls"))`, and configure hooks:
  - `ATTENDANCE["AUTH_CLASSES"]` — host auth instead of API keys (Care360: its Keycloak/DRF auth).
  - `ATTENDANCE["TENANT_RESOLVER"]` — dotted path to `fn(request) -> Tenant` (Care360: from
    `X-Facility-ID`, mapping facility id to `Tenant.external_id`, auto-creating the tenant).
  - `ATTENDANCE["PERMISSION_CLASSES"]` — host role checks.
- **Non-Django host:** run `standalone/`, create a tenant API key with `create_api_key`, call the
  REST API (or use `packages/sdk`). Sync staff with `PUT people/by-external-id/{id}`.
- **Care360 frontend:** `features/attendance/` (`api.ts`, `actions.ts`, `labels.ts`,
  `components/`) and pages under `app/(dashboard)/attendance/`, calling Care360's Django API
  (`/api/v1/attendance/...`) through the existing `api` client from server code, following
  existing feature conventions and role-gated navigation.

## Data model

All models carry `tenant` (FK) except `Tenant`. Timestamps stored in UTC; `Tenant.timezone`
(IANA) defines local dates.

| Model | Fields |
|---|---|
| `Tenant` | `external_id` (unique), `name`, `timezone` |
| `ApiKey` | `tenant`, `name`, `prefix`, `hashed_key`, `scope` (`host` \| `agent`), `created_at`, `revoked_at` |
| `Person` | `external_id` (unique per tenant), `name`, `department`, `is_active` |
| `Device` | `serial` (unique per tenant), `name`, `ip`, `port`, `location`, `last_seen_at`, `last_sync_at`, `clock_offset_s` |
| `DeviceUser` | `device`, `device_user_id` (pyzk `user_id`, string), `name_on_device`, `person` (nullable). Unique `(device, device_user_id)` |
| `Punch` | `person` (nullable), `device` (nullable for manual), `device_user_id`, `timestamp`, `punch_type` (`in`/`out`/`unknown`, from pyzk `punch`), `verify_method` (pyzk `status`), `source` (`device`/`manual`), `note`, `created_by`. Unique `(device, device_user_id, timestamp)` |
| `Shift` | `name`, `start_time`, `end_time` (overnight when `end_time <= start_time`), `grace_late_min`, `grace_early_min`, `break_min` |
| `ShiftAssignment` | `person`, `shift`, `date_from`, `date_to` (nullable = open-ended), `weekdays` (bitmask, Mon=1) |
| `DailyRecord` | `person`, `date`, `shift` (nullable), `shift_start`, `shift_end` (snapshot datetimes), `first_in`, `last_out`, `worked_min`, `late_min`, `early_leave_min`, `overtime_min`, `status`, `is_manual_override`, `override_note`. Unique `(person, date)` |
| `DeviceJob` | `device`, `kind` (`push_user`/`delete_user`/`sync_time`), `payload` (JSON), `status` (`pending`/`claimed`/`done`/`failed`), `error`, timestamps |

An assignment covers a day when the day is within `date_from..date_to` and its weekday bit is set.
If several assignments cover a day, the one with the latest `date_from` wins (ties: newest).

## Daily status engine

Pure function: `compute(shift_window | None, punches, rules) -> DailyResult`.

- Punch window for a scheduled day: `[shift_start - WINDOW_BEFORE, shift_end + WINDOW_AFTER]`,
  defaults 4h and 6h (settings). Overnight shifts end on the next calendar day; the record belongs
  to the shift's start date.
- `first_in` = earliest punch in window, `last_out` = latest punch in window (only if it differs
  from `first_in`). `punch_type` ignored unless `ATTENDANCE["TRUST_PUNCH_TYPE"]` is true, in which
  case first `in` and last `out` are used.
- Late when `first_in > shift_start + grace_late`; then `late_min = first_in - shift_start`
  (counted from shift start, not from the end of grace), else 0. Early leave when
  `last_out < shift_end - grace_early`; then `early_leave_min = shift_end - last_out`, else 0.
- `worked_min = last_out - first_in - break_min` (floored at 0);
  `overtime_min = max(0, worked_min - (scheduled_min - break_min))`.
- Status precedence: `off` (no shift) → `scheduled` (no punches, shift not yet started + grace)
  → `absent` (no punches) → `on_duty` (shift still running: one punch, or `now < shift_end`;
  shown as `late` instead when the arrival was late) → `incomplete` (one punch, window closed)
  → `late` → `early_leave` → `present`. The engine takes `now` so today's records are honest. `leave` and `holiday` are only set by manual override.
  Days with no shift but with punches: status `off`, worked time still computed from
  first/last punch of the calendar day.
- Recompute triggers: punch ingestion (affected person/dates), punch mapping changes,
  shift/assignment changes (affected range), and nightly `recompute_daily` (yesterday, to mark
  absences). Records with `is_manual_override` are never overwritten.

## REST API (prefix `/attendance/`)

- `me/` returns the resolved tenant and caller (integration smoke test).
- `devices/` CRUD; `device-users/` list (filters: device, `unmapped=true`), `PATCH` to map
  `person`; `devices/{id}/jobs/` create/list.
- `people/` CRUD; `PUT people/by-external-id/{external_id}` idempotent upsert.
- `punches/` list (filters: person, device, date range, `unmapped=true`), `POST` manual punch;
  `POST punches/batch` (agent scope only, up to 500 records, idempotent; returns
  `{created, duplicates, unmapped}`).
- `shifts/`, `shift-assignments/` CRUD.
- `daily-records/` list (filters: date range, person, department, status); a single `date`
  that is today or yesterday first computes missing/stale records (`ENSURE_TTL_SECONDS`, 60).
  `PATCH` sets an override; `POST daily-records/{id}/reset/` clears it;
  `GET daily-records/summary/?date=` returns counts by status.
- `reports/summary?from=&to=&group=person|department` with `format=json|csv|xlsx`.
- `agent/heartbeat` (device statuses, clock offsets, counts, optional device user list;
  unknown serials are registered automatically); `agent/jobs/claim`, `agent/jobs/{id}/complete`.
- Serializer and enum names are prefixed `Attendance…` so they never collide with a host's
  OpenAPI components; `attendance.schema.ENUM_NAME_OVERRIDES` is provided for drf-spectacular.

Pagination, filtering and error shape follow DRF defaults, overridable by host settings. Agent
keys cannot call host endpoints and vice versa.

## Agent (`attendance-agent`)

- Config `agent.yaml`: API URL, agent key, poll interval (default 60s), devices
  (serial, ip, port, password, timeout, `force_udp`, `ommit_ping`).
- Loop per device: connect with `pyzk` → `get_attendance()` → filter records newer than the
  device's local cursor → insert into SQLite outbox → disconnect. Uploader drains the outbox in
  batches with exponential backoff; rows are deleted only after a successful response. Cursor and
  outbox survive restarts.
- Never clears device logs unless `clear_after_upload: true`, and then only after all records up
  to the cursor are confirmed uploaded.
- Heartbeat every poll: reachable/unreachable per device, device time vs. agent time.
- Jobs: claims pending jobs, runs `set_user` / `delete_user` / `set_time`, reports result.
- Runs as a Windows service (via `nssm` or `pywin32`) or a systemd unit; logs to file.

## Care360 UI (`features/attendance`, `app/(dashboard)/attendance/`)

- **Today:** counts by status and filterable list by department.
- **Punch log:** filterable table; manual punch entry.
- **Daily records:** table by date range; override drawer (status, times, note).
- **Shifts & roster:** shift list/editor; assignments per person or department.
- **Devices:** online/offline (from `last_seen_at`), clock drift warning (> 2 min),
  unmapped users queue with mapping, push-user jobs.
- **Reports:** summary by person/department and period; CSV/XLSX export.

## Error handling

- Device unreachable: agent logs and continues; device shown offline once `last_seen_at` is
  older than 3 poll intervals.
- Unmapped device user: punch stored with `person=null`, listed in "needs mapping"; mapping
  backfills `person` on that device user's punches and recomputes affected days.
- Duplicate uploads: unique constraint, counted as `duplicates`, not errors.
- Clock drift: shown in UI; optional `sync_time` job.
- Invalid batch rows: rejected individually with per-row errors; the rest are accepted.

## Testing

- Engine: table-driven pytest cases (normal, late within/beyond grace, early leave, overnight,
  incomplete, absent, off-day punches, overtime, timezone boundaries).
- API: pytest-django tests per endpoint, including scope separation and tenant isolation.
- Agent: fake ZK device implementing the `pyzk` calls used; outbox resilience across
  simulated network failures and restarts.
- Care360: `pnpm typecheck` and `pnpm build`.
