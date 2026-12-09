# Attendance module — documentation

Staff attendance from ZKTeco fingerprint/face devices, built to drop into any system.
Care360 is the first host.

> Status: designed and planned; not yet implemented. These documents describe the system the
> implementation plans build. Where a detail changes during implementation, update the doc in the
> same commit.

## How it fits together

```
 Facility LAN                                   Server (cloud or on-prem)
┌───────────────────────────┐                 ┌──────────────────────────────────────────┐
│ ZKTeco devices (TCP 4370) │                 │ Host system (e.g. Care360 Django backend) │
│   ▲  pyzk                 │   HTTPS         │  └─ django-attendance app                 │
│   │                       │  Api-Key agent  │      models · engine · REST API           │
│ attendance-agent ─────────┼───────────────▶ │      /api/v1/attendance/...               │
│  SQLite outbox + cursor   │  punches/batch  │                     ▲                     │
│  heartbeat · jobs         │  heartbeat/jobs │                     │ host auth           │
└───────────────────────────┘                 └─────────────────────┼─────────────────────┘
                                                                    │
                                              Host frontend (e.g. Care360 Next.js)
                                              server code calls the API; browser never does
```

1. The **agent** on the LAN polls each device with pyzk, queues new punches in a local SQLite
   outbox, and uploads them in idempotent batches. It survives network outages and restarts.
2. The **Django app** stores punches, links device users to people, applies shifts, and computes
   one **daily record** per person per day (present, late, absent…).
3. The **host** reads and manages everything through the REST API: from its own backend (Django
   hosts mount the app), or through the standalone service and the TypeScript SDK.

## Documents

| Document | For |
|---|---|
| [apps/attendance.md](apps/attendance.md) | The Django app: data model, daily rules, settings, services, commands |
| [api.md](api.md) | REST API reference: auth, tenants, every endpoint with examples |
| [apps/agent.md](apps/agent.md) | Installing and running the on-site agent (Windows and Linux), troubleshooting |
| [apps/standalone.md](apps/standalone.md) | Running the API as its own service (Docker + Postgres) |
| [apps/sdk.md](apps/sdk.md) | The TypeScript client |
| [integration/django-host.md](integration/django-host.md) | Adding the app to any Django project |
| [integration/care360.md](integration/care360.md) | Care360 specifics: backend settings, roles, screens |
| [superpowers/specs/2026-12-09-attendance-module-design.md](superpowers/specs/2026-12-09-attendance-module-design.md) | The approved design |
| [superpowers/plans/](superpowers/plans/) | Implementation plans 1–4 |

## Implementation order

1. [Django app](superpowers/plans/2026-12-09-01-django-app.md): models, engine, API, reports.
2. [Agent](superpowers/plans/2026-12-09-02-agent.md): needs plan 1's agent endpoints.
3. [Standalone + SDK](superpowers/plans/2026-12-09-03-standalone-and-sdk.md): needs plan 1.
4. [Care360 UI](superpowers/plans/2026-12-09-04-care360-ui.md): needs plan 1 mounted in the
   Care360 backend.

Plans 2 and 3 can run in parallel once plan 1 is done.

## Glossary

| Term | Meaning |
|---|---|
| Tenant | One facility or organisation; all data is scoped to it. `external_id` is the host's id for it. |
| Person | A member of staff. `external_id` is the host's id for them. |
| Device user | A user enrolled on a device (pyzk `user_id`), linked to a person or not yet. |
| Punch | One clock event from a device (or added by hand). |
| Shift / assignment | Working hours, and who works them on which days. |
| Daily record | One person's computed day: first in, last out, minutes worked/late/early/overtime, status. |
| Override | A daily record set by hand (leave, holiday, missed punch); never recomputed. |
| Agent key / host key | API keys: the agent can only upload; the host can only use host endpoints. |
