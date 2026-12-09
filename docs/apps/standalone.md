# Standalone attendance service

For hosts that are not Django (Laravel, Rails, Node, .NET…): run the attendance API as its own
service and call it over HTTP. It is a minimal Django project (`standalone/`) that only mounts the
app; all behaviour comes from `django-attendance`.

## Run with Docker Compose

```bash
cd standalone
cp .env.example .env          # set DJANGO_SECRET_KEY, POSTGRES_PASSWORD, hosts
docker compose up -d --build
docker compose exec web python manage.py create_api_key --tenant my-org --name "Host app" --scope host --timezone Africa/Nairobi
docker compose exec web python manage.py create_api_key --tenant my-org --name "Head office agent" --scope agent
```

Services:

| Service | Does |
|---|---|
| `db` | Postgres 16, data in the `pgdata` volume |
| `web` | Migrates, then serves gunicorn on port 8000 |
| `scheduler` | Runs `recompute_daily` every hour (idempotent; marks yesterday's absences) |

Put a TLS reverse proxy (nginx, Caddy, a cloud load balancer) in front of port 8000 and set
`DJANGO_BEHIND_TLS_PROXY=1`.

## URLs

| Path | |
|---|---|
| `/attendance/…` | The API ([api.md](../api.md)) |
| `/schema/` | OpenAPI 3 schema |
| `/docs/` | Swagger UI (authorize with `Api-Key att_…`) |
| `/healthz/` | `ok` for load balancers |

## Environment

| Variable | Default | Notes |
|---|---|---|
| `DJANGO_SECRET_KEY` | — | Required unless `DJANGO_DEBUG=1` |
| `DJANGO_DEBUG` | `0` | `1` only for local development |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Comma-separated origins |
| `DJANGO_BEHIND_TLS_PROXY` | `0` | `1` trusts `X-Forwarded-Proto` and enables HTTPS-only settings |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | — | When `POSTGRES_DB` is unset, SQLite is used |
| `SQLITE_PATH` | `standalone/db.sqlite3` | SQLite file (development) |
| `ATTENDANCE_TENANT_DEFAULT_TIMEZONE` | `UTC` | For tenants created on first use |
| `WEB_WORKERS` | 3 | gunicorn workers |
| `LOG_LEVEL` | `INFO` | |

## Calling it from another system

1. Create a **host** key for each tenant (one per facility/organisation).
2. Keep the key on your server; never send it to a browser.
3. Sync staff: `PUT /attendance/people/by-external-id/{your staff id}/` whenever staff change.
4. Read `daily-records/`, `daily-records/summary/`, `reports/summary/` for screens and payroll.
5. Use the [TypeScript SDK](sdk.md) from Node, or generate a client for your language from
   `/schema/` (e.g. openapi-generator).

## Run without Docker

```bash
pip install django-attendance gunicorn "psycopg[binary]"
cd standalone
export DJANGO_SECRET_KEY=… POSTGRES_DB=attendance POSTGRES_USER=… POSTGRES_PASSWORD=… POSTGRES_HOST=…
python manage.py migrate
gunicorn project.wsgi:application --bind 0.0.0.0:8000
# and a nightly/hourly cron: python manage.py recompute_daily
```

## Backups

Back up the Postgres database. Punches can be re-uploaded from devices that were not cleared
(`attendance-agent reset-cursor`), but corrections, shifts and links exist only in the database.
