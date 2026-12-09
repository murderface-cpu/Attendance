# Attendance REST API

All paths are relative to where the app is mounted: `/attendance/` in the standalone service,
`/api/v1/attendance/` in Care360. The live OpenAPI schema is at `/schema/` (standalone) or in the
host's schema; component names all start with `Attendance`.

## Authentication and tenants

Two kinds of caller:

| Caller | Credentials | Can use |
|---|---|---|
| Agent | `Authorization: Api-Key att_…` with an **agent** key | `punches/batch/`, `agent/*` only |
| Host | A **host** API key, or the host's own auth (configured with `AUTH_CLASSES`) | Everything else |

The tenant comes from the API key. With host auth, `TENANT_RESOLVER` decides, e.g. the
`X-Facility-ID` header. Every query is limited to that tenant; ids from other tenants are
"not found" or rejected as invalid.

| Status | Meaning |
|---|---|
| 401 | Missing, malformed, invalid or revoked API key |
| 403 | Wrong scope (agent key on a host endpoint or the reverse), no tenant, or the host's permission classes said no |
| 400 | Validation errors: `{"field": ["message"]}` (or the host's error shape if it sets a DRF exception handler) |
| 404 | Not found in this tenant |

Lists are paginated: `?page=2&page_size=100` (max 500), response
`{"count", "next", "previous", "results"}`. Dates are `YYYY-MM-DD` in the tenant's timezone;
timestamps are ISO 8601 with offset.

## Integration check

`GET me/` → `200 {"tenant": {"id", "external_id", "name", "timezone"}, "caller": "api-key:host"}`

## People

| Method | Path | Notes |
|---|---|---|
| GET | `people/` | Filters: `q` (name or external id), `department`, `is_active` |
| POST | `people/` | `{"external_id", "name", "department", "is_active"}` → 201 |
| GET/PATCH/DELETE | `people/{id}/` | |
| PUT | `people/by-external-id/{external_id}/` | Upsert: 201 created, 200 updated. Body `{"name", "department"?, "is_active"?}` |

Sync staff from a host by calling the upsert for each staff member whenever they change.

## Devices and device users

| Method | Path | Notes |
|---|---|---|
| GET | `devices/` | Each device also has `is_online`, `clock_drift_warning`, `unmapped_users` |
| POST/PATCH/DELETE | `devices/`, `devices/{id}/` | Devices are normally created by the agent's heartbeat; editing `name` and `location` is typical |
| GET | `device-users/` | Filters: `device`, `person`, `unmapped=true` |
| PATCH | `device-users/{id}/` | `{"person": "<uuid>" \| null}` links or unlinks; that user's punches move with the link and affected days are recomputed |
| GET/POST | `devices/{device_id}/jobs/` | Queue work for the agent (below) |

Job bodies:

```json
{"kind": "push_user", "payload": {"user_id": "42", "name": "ANN W", "person": "<uuid, optional>",
                                  "privilege": 0, "password": "", "card": 0}}
{"kind": "delete_user", "payload": {"user_id": "42"}}
{"kind": "sync_time", "payload": {}}
```

`push_user` with `person` links the new device user to that person immediately. `user_id` is up to
9 digits; `name` up to 24 characters (device limits).

## Punches

| Method | Path | Notes |
|---|---|---|
| GET | `punches/` | Filters: `person`, `device`, `source` (device/manual), `unmapped=true`, `date_from`, `date_to`. Newest first |
| POST | `punches/` | Manual punch: `{"person", "timestamp", "punch_type"?, "note"}`. `source` becomes `manual`, `created_by` the caller |
| DELETE | `punches/{id}/` | Manual punches only (device punches → 400) |

## Shifts and assignments

| Method | Path | Notes |
|---|---|---|
| GET/POST | `shifts/` | `{"name", "start_time": "20:00", "end_time": "08:00", "grace_late_min", "grace_early_min", "break_min"}`; response adds `is_overnight` |
| PATCH/DELETE | `shifts/{id}/` | Editing recomputes assignees; deleting an assigned shift → 400 |
| GET/POST | `shift-assignments/` | `{"person", "shift", "date_from", "date_to"?, "weekdays": 31}`. Filters: `person`, `shift`, `active_on=YYYY-MM-DD` |
| PATCH/DELETE | `shift-assignments/{id}/` | Recomputes the affected range |

`weekdays` is a bitmask: Monday = 1, Tuesday = 2, Wednesday = 4, Thursday = 8, Friday = 16,
Saturday = 32, Sunday = 64. Mon–Fri = 31, every day = 127.

## Daily records

| Method | Path | Notes |
|---|---|---|
| GET | `daily-records/` | Filters: `date`, `date_from`, `date_to`, `person`, `department`, `status`. With `date` = today or yesterday, missing and stale records are computed first |
| GET | `daily-records/summary/?date=YYYY-MM-DD` | `{"date", "counts": {"present": 12, "late": 3, …every status…}, "total": 20}` |
| PATCH | `daily-records/{id}/` | Override: `{"status", "first_in"?, "last_out"?, "note"}` → `is_manual_override: true`; worked minutes recomputed from the given times |
| POST | `daily-records/{id}/reset/` | Clears the override and recomputes (204 if the day no longer has a record) |

Record fields: `person`, `person_name`, `person_external_id`, `department`, `date`, `shift`,
`shift_name`, `shift_start`, `shift_end`, `first_in`, `last_out`, `worked_min`, `late_min`,
`early_leave_min`, `overtime_min`, `status`, `is_manual_override`, `override_note`, `override_by`,
`computed_at`. Statuses are described in [apps/attendance.md](apps/attendance.md#daily-rules).

## Reports

`GET reports/summary/?from=2026-12-01&to=2026-12-31&group=person|department&department=Lab&format=json|csv|xlsx`

At most 366 days. `format=csv` / `xlsx` returns a file with
`Content-Disposition: attachment; filename="attendance-<from>-<to>.<ext>"`.

Row (by person): `person_id`, `external_id`, `name`, `department`, `scheduled_days` (records that
are not `off`), `present_days` (present, late, early leave, on duty), `late_days`,
`early_leave_days`, `absent_days`, `incomplete_days`, `leave_days`, `holiday_days`, `worked_min`,
`late_min`, `overtime_min`. By department the person columns are left out.

## Agent endpoints

Agent key only. The agent in `agent/` implements these; another agent (or a device push bridge)
can too.

### `POST punches/batch/`
```json
{"device": "CKJG201960123",
 "records": [{"user_id": "7", "timestamp": "2026-12-01T08:01:00", "punch": 0, "status": 1}]}
```
Naive timestamps are in the tenant's timezone. Up to 500 records. Response:
```json
{"created": 1, "duplicates": 0, "unmapped": 1, "errors": [{"index": 3, "errors": {"timestamp": ["…"]}}]}
```
Duplicates (same device, user and time) are counted, not errors, so retries are safe. Bad rows are
reported by index; the rest are stored. Unknown device serial → 404 (send a heartbeat first).

### `POST agent/heartbeat/`
```json
{"agent_version": "0.1.0", "devices": [{
  "serial": "CKJG201960123", "name": "Main gate", "ip": "192.168.1.201", "port": 4370,
  "online": true, "device_time": "2026-12-01T08:00:03", "user_count": 120, "record_count": 5300,
  "users": [{"user_id": "7", "name": "ANN W"}]}]}
```
Registers unknown serials, updates `last_seen_at` and clock offset for online devices, and upserts
device users when `users` is present. → `{"devices": 1}`.

### `POST agent/jobs/claim/`
`{"devices": ["CKJG201960123"]}` (optional filter) → `[{"id", "device": "<serial>", "kind", "payload"}]`.
Claimed jobs not completed within 10 minutes are handed out again.

### `POST agent/jobs/{id}/complete/`
`{"ok": true, "error": ""}` → 204.
