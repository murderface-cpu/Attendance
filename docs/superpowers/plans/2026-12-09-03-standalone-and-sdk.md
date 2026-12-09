# Standalone Service and TypeScript SDK Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let systems that are not Django use the attendance app: a ready-to-run Django project (Docker + Postgres) that only mounts the app, and a typed TypeScript client generated from its OpenAPI schema.

**Architecture:** `standalone/` is a minimal, environment-configured Django project that mounts `attendance.urls` at `/attendance/`, plus OpenAPI at `/schema/` and Swagger UI at `/docs/`. `packages/sdk` generates types from a prefix-free schema (paths like `/people/`) so the client works wherever the app is mounted; the caller passes the mount URL as `baseUrl`.

**Tech Stack:** Django ≥ 4.2, gunicorn ≥ 22, psycopg 3, Docker / Docker Compose, Postgres 16; TypeScript 5, openapi-fetch 0.17, openapi-typescript 7, vitest 3.

**Spec:** `docs/superpowers/specs/2026-12-09-attendance-module-design.md`

Plan 3 of 4. Requires plan 1 complete. Reference docs: `docs/apps/standalone.md`, `docs/apps/sdk.md`.

## Global Constraints

- The standalone project adds no models and no business logic; everything comes from `django-attendance`.
- Every secret comes from the environment; nothing secret is committed. `.env` is git-ignored.
- Production refuses to start without `DJANGO_SECRET_KEY`.
- The SDK's paths have no mount prefix (`/people/`, not `/attendance/people/`).
- The SDK sends `Authorization: Api-Key <key>` when given `apiKey`; it never runs in a browser with a key (document this).
- Commit messages: Conventional Commits, one line.

## File Structure

```
standalone/
  manage.py
  project/__init__.py  settings.py  urls.py  wsgi.py
  docker-compose.yml
  .env.example
  test_smoke.py
Dockerfile                    (repo root, build context = repo root)
.dockerignore
tests/sdk_settings.py         schema settings with the mount prefix trimmed
packages/sdk/
  package.json  tsconfig.json  vitest.config.ts  README.md
  openapi.yaml               generated, committed (so the SDK builds without Python)
  src/schema.d.ts            generated, committed
  src/index.ts
  test/client.test.ts
```

---

### Task 1: Standalone Django project

**Files:**
- Create: `standalone/manage.py`, `standalone/project/__init__.py`, `standalone/project/settings.py`, `standalone/project/urls.py`, `standalone/project/wsgi.py`
- Test: `standalone/test_smoke.py`

**Interfaces:**
- Produces: environment variables `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` (`1`/`0`), `DJANGO_ALLOWED_HOSTS` (comma list), `DJANGO_CSRF_TRUSTED_ORIGINS`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `SQLITE_PATH`, `ATTENDANCE_TENANT_DEFAULT_TIMEZONE`, `DJANGO_BEHIND_TLS_PROXY` (`1` trusts `X-Forwarded-Proto`). URLs `/attendance/…`, `/schema/`, `/docs/`, `/healthz/`.

- [ ] **Step 1: Write the failing smoke test** — `standalone/test_smoke.py`:
```python
"""Runs the standalone project in a subprocess so it never mixes with tests.settings."""
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def manage(*args, tmp_path):
    env = {**os.environ, "DJANGO_DEBUG": "0", "DJANGO_SECRET_KEY": "smoke-test-secret-key-0123456789abcdef",
           "SQLITE_PATH": str(tmp_path / "db.sqlite3"), "PYTHONPATH": str(HERE.parent / "src")}
    env.pop("DJANGO_SETTINGS_MODULE", None)
    return subprocess.run([sys.executable, "manage.py", *args], cwd=HERE, env=env, capture_output=True, text=True)


def test_check_migrate_and_key(tmp_path):
    assert manage("check", "--deploy", "--fail-level", "ERROR", tmp_path=tmp_path).returncode == 0
    assert manage("migrate", "--noinput", tmp_path=tmp_path).returncode == 0
    out = manage("create_api_key", "--tenant", "acme", "--name", "host", "--scope", "host", tmp_path=tmp_path)
    assert out.returncode == 0 and out.stdout.strip().splitlines()[-1].startswith("att_")


def test_refuses_to_start_without_secret_in_production(tmp_path):
    env = {**os.environ, "DJANGO_DEBUG": "0", "PYTHONPATH": str(HERE.parent / "src")}
    env.pop("DJANGO_SECRET_KEY", None)
    env.pop("DJANGO_SETTINGS_MODULE", None)
    r = subprocess.run([sys.executable, "manage.py", "check"], cwd=HERE, env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "DJANGO_SECRET_KEY" in r.stderr
```

- [ ] **Step 2: Run** `python -m pytest standalone/test_smoke.py -p no:django -v` → FAIL (no `manage.py`). (`-p no:django` stops pytest-django from loading `tests.settings` for this file.)

- [ ] **Step 3: Implement**

`standalone/manage.py`:
```python
#!/usr/bin/env python
import os
import sys

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
```

`standalone/project/__init__.py`: empty.

`standalone/project/settings.py`:
```python
"""Standalone attendance service. Everything is configured through environment variables."""
import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

from attendance.schema import ENUM_NAME_OVERRIDES

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


DEBUG = env("DJANGO_DEBUG", "0") == "1"
SECRET_KEY = env("DJANGO_SECRET_KEY") or ("dev-only-insecure-key" if DEBUG else None)
if not SECRET_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY (or DJANGO_DEBUG=1 for local development).")
ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "attendance",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "project.urls"
WSGI_APPLICATION = "project.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
}]

if env("POSTGRES_DB"):
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("POSTGRES_DB"),
        "USER": env("POSTGRES_USER", "attendance"),
        "PASSWORD": env("POSTGRES_PASSWORD", ""),
        "HOST": env("POSTGRES_HOST", "localhost"),
        "PORT": env("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }}
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                             "NAME": env("SQLITE_PATH", str(BASE_DIR / "db.sqlite3"))}}

USE_TZ = True
TIME_ZONE = "UTC"
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "UNAUTHENTICATED_USER": None,
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Attendance API",
    "VERSION": "0.1.0",
    "ENUM_NAME_OVERRIDES": ENUM_NAME_OVERRIDES,
    "COMPONENT_SPLIT_REQUEST": True,
    "APPEND_COMPONENTS": {"securitySchemes": {"ApiKey": {
        "type": "apiKey", "in": "header", "name": "Authorization",
        "description": "Api-Key <key>, from `manage.py create_api_key`"}}},
    "SECURITY": [{"ApiKey": []}],
}
ATTENDANCE = {"TENANT_DEFAULT_TIMEZONE": env("ATTENDANCE_TENANT_DEFAULT_TIMEZONE", "UTC")}

if env("DJANGO_BEHIND_TLS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
SILENCED_SYSTEM_CHECKS = [] if env("DJANGO_BEHIND_TLS_PROXY") == "1" else [
    "security.W004", "security.W008", "security.W012", "security.W016"]

LOGGING = {
    "version": 1,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}
```

`standalone/project/urls.py`:
```python
from django.http import HttpResponse
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path("attendance/", include("attendance.urls")),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("healthz/", lambda request: HttpResponse("ok", content_type="text/plain")),
]
```

`standalone/project/wsgi.py`:
```python
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "project.settings")
application = get_wsgi_application()
```

- [ ] **Step 4: Run** `python -m pytest standalone/test_smoke.py -p no:django -v` → 2 passed. If `check --deploy` reports an error (not a warning), fix the setting it names.

- [ ] **Step 5: Commit**
```bash
git add standalone
git commit -m "feat: add environment-configured standalone Django project for the attendance app"
```

---

### Task 2: Docker image and Compose stack

**Files:**
- Create: `Dockerfile`, `.dockerignore`, `standalone/docker-compose.yml`, `standalone/.env.example`
- Modify: `.gitignore` (add `standalone/.env`)

**Interfaces:**
- Produces: image serving gunicorn on port 8000; Compose services `db` (Postgres 16), `web`, `scheduler` (runs `recompute_daily` hourly; idempotent).

- [ ] **Step 1: Write the files**

`Dockerfile`:
```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . "gunicorn>=22" "psycopg[binary]>=3.1"
COPY standalone ./standalone
WORKDIR /app/standalone
RUN useradd --create-home --uid 10001 app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz/')"
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn project.wsgi:application --bind 0.0.0.0:8000 --workers ${WEB_WORKERS:-3} --access-logfile -"]
```

`.dockerignore`:
```
.git
**/__pycache__
**/*.pyc
.venv
dist
build
agent
packages
docs
tests
standalone/.env
standalone/db.sqlite3
```

`standalone/.env.example`:
```bash
# Copy to .env next to docker-compose.yml. Never commit .env.
DJANGO_SECRET_KEY=change-me-to-50-random-characters
DJANGO_ALLOWED_HOSTS=attendance.example.org,localhost
DJANGO_CSRF_TRUSTED_ORIGINS=https://attendance.example.org
DJANGO_BEHIND_TLS_PROXY=1
POSTGRES_DB=attendance
POSTGRES_USER=attendance
POSTGRES_PASSWORD=change-me
POSTGRES_HOST=db
ATTENDANCE_TENANT_DEFAULT_TIMEZONE=Africa/Nairobi
```

`standalone/docker-compose.yml`:
```yaml
services:
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: ${POSTGRES_DB}
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
      interval: 5s
      retries: 10
    restart: unless-stopped
  web:
    build: { context: .., dockerfile: Dockerfile }
    env_file: .env
    ports: ["8000:8000"]
    depends_on: { db: { condition: service_healthy } }
    restart: unless-stopped
  scheduler:
    build: { context: .., dockerfile: Dockerfile }
    env_file: .env
    command: ["sh", "-c", "while true; do python manage.py recompute_daily; sleep 3600; done"]
    depends_on: { web: { condition: service_started } }
    restart: unless-stopped
volumes:
  pgdata:
```

Append to `.gitignore`:
```
standalone/.env
```

- [ ] **Step 2: Verify (needs Docker)**

```bash
cd standalone
copy .env.example .env        # then set DJANGO_BEHIND_TLS_PROXY=0 for a local test
docker compose up -d --build
docker compose exec web python manage.py create_api_key --tenant demo --name host --scope host --timezone Africa/Nairobi
curl -s http://localhost:8000/healthz/
curl -s -H "Authorization: Api-Key <key printed above>" http://localhost:8000/attendance/me/
docker compose down
```
Expected: `ok`, then `{"tenant": {"external_id": "demo", …}, "caller": "api-key:host"}`. If Docker is not installed, record that this step was skipped.

- [ ] **Step 3: Commit**
```bash
git add Dockerfile .dockerignore .gitignore standalone
git commit -m "feat: add Docker image and Compose stack for the standalone attendance service"
```

---

### Task 3: TypeScript SDK

**Files:**
- Create: `tests/sdk_settings.py`, `packages/sdk/package.json`, `packages/sdk/tsconfig.json`, `packages/sdk/vitest.config.ts`, `packages/sdk/src/index.ts`, `packages/sdk/test/client.test.ts`, `packages/sdk/README.md`
- Generated (committed): `packages/sdk/openapi.yaml`, `packages/sdk/src/schema.d.ts`

**Interfaces:**
- Produces: `createAttendanceClient({ baseUrl, apiKey?, headers?, fetch? })` → openapi-fetch client typed by `paths`; `AttendanceApiError { status: number; body: unknown }` thrown for non-2xx; type exports `paths`, `components`, `Schemas`.

- [ ] **Step 1: Prefix-free schema settings** — `tests/sdk_settings.py`:
```python
"""Schema for the SDK: same API, paths without the /attendance mount prefix."""
from .settings import *  # noqa: F401,F403
from .settings import SPECTACULAR_SETTINGS

SPECTACULAR_SETTINGS = {**SPECTACULAR_SETTINGS, "SCHEMA_PATH_PREFIX": "/attendance", "SCHEMA_PATH_PREFIX_TRIM": True}
```

Run: `python manage.py spectacular --settings tests.sdk_settings --validate --file packages/sdk/openapi.yaml`
Expected: file written; `grep "^  /people/:" packages/sdk/openapi.yaml` matches.

- [ ] **Step 2: Package files**

`packages/sdk/package.json`:
```json
{
  "name": "@attendance/sdk",
  "version": "0.1.0",
  "description": "Typed client for the attendance API",
  "type": "module",
  "main": "dist/index.js",
  "types": "dist/index.d.ts",
  "files": ["dist", "openapi.yaml"],
  "scripts": {
    "schema": "cd ../.. && python manage.py spectacular --settings tests.sdk_settings --validate --file packages/sdk/openapi.yaml",
    "generate": "openapi-typescript openapi.yaml -o src/schema.d.ts",
    "build": "tsc -p tsconfig.json",
    "test": "vitest run",
    "typecheck": "tsc -p tsconfig.json --noEmit"
  },
  "dependencies": { "openapi-fetch": "^0.17.0" },
  "devDependencies": { "openapi-typescript": "^7.13.0", "typescript": "^5.6.0", "vitest": "^3.0.0" }
}
```

`packages/sdk/tsconfig.json`:
```json
{
  "compilerOptions": {
    "target": "ES2022",
    "module": "ESNext",
    "moduleResolution": "Bundler",
    "strict": true,
    "declaration": true,
    "outDir": "dist",
    "rootDir": "src",
    "skipLibCheck": true,
    "lib": ["ES2022", "DOM"]
  },
  "include": ["src"]
}
```

`packages/sdk/vitest.config.ts`:
```ts
import { defineConfig } from "vitest/config";

export default defineConfig({ test: { include: ["test/**/*.test.ts"] } });
```

Run: `cd packages/sdk && npm install && npm run generate`
Expected: `src/schema.d.ts` created; it contains `"/people/": {`.

- [ ] **Step 3: Write the failing test** — `packages/sdk/test/client.test.ts`:
```ts
import { describe, expect, it, vi } from "vitest";
import { AttendanceApiError, createAttendanceClient } from "../src/index";

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

const requestOf = (call: unknown[]) =>
  call[0] instanceof Request ? call[0] : new Request(String(call[0]), call[1] as RequestInit);

describe("createAttendanceClient", () => {
  it("joins the mount URL and sends the API key", async () => {
    const fetch = vi.fn(async () => json({ count: 0, results: [] }));
    const client = createAttendanceClient({
      baseUrl: "https://x.test/api/v1/attendance/",
      apiKey: "att_a_b",
      fetch,
    });
    const { data } = await client.GET("/people/");
    expect(data?.count).toBe(0);
    const req = requestOf(fetch.mock.calls[0]);
    expect(req.url).toBe("https://x.test/api/v1/attendance/people/");
    expect(req.headers.get("Authorization")).toBe("Api-Key att_a_b");
  });

  it("passes extra headers for host-authenticated setups", async () => {
    const fetch = vi.fn(async () => json({ count: 0, results: [] }));
    const client = createAttendanceClient({
      baseUrl: "https://x.test/attendance",
      headers: { Authorization: "Bearer t", "X-Facility-ID": "f1" },
      fetch,
    });
    await client.GET("/people/");
    const req = requestOf(fetch.mock.calls[0]);
    expect(req.headers.get("Authorization")).toBe("Bearer t");
    expect(req.headers.get("X-Facility-ID")).toBe("f1");
  });

  it("throws AttendanceApiError with the body", async () => {
    const fetch = vi.fn(async () => json({ detail: "nope" }, 403));
    const client = createAttendanceClient({ baseUrl: "https://x.test/attendance", apiKey: "k", fetch });
    await expect(client.GET("/people/")).rejects.toMatchObject({
      name: "AttendanceApiError",
      status: 403,
      body: { detail: "nope" },
    });
    expect(AttendanceApiError).toBeDefined();
  });
});
```

- [ ] **Step 4: Run** `npm test` → FAIL (`Cannot find module '../src/index'`).

- [ ] **Step 5: Implement** — `packages/sdk/src/index.ts`:
```ts
import createClient, { type Middleware } from "openapi-fetch";
import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];

/** A non-2xx answer from the attendance API. `body` is the parsed JSON, or null. */
export class AttendanceApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly body: unknown,
  ) {
    super(`Attendance API returned ${status}`);
    this.name = "AttendanceApiError";
  }
}

export interface AttendanceClientOptions {
  /** Where the app is mounted, e.g. https://host/attendance or https://host/api/v1/attendance */
  baseUrl: string;
  /** A host-scope key from `manage.py create_api_key`. Server-side only: never ship it to a browser. */
  apiKey?: string;
  /** Extra headers, e.g. a host's own Authorization and X-Facility-ID. */
  headers?: Record<string, string>;
  fetch?: typeof globalThis.fetch;
}

export function createAttendanceClient({ baseUrl, apiKey, headers = {}, fetch }: AttendanceClientOptions) {
  const client = createClient<paths>({
    baseUrl: baseUrl.replace(/\/+$/, ""),
    fetch,
    headers: { ...(apiKey ? { Authorization: `Api-Key ${apiKey}` } : {}), ...headers },
  });
  const throwOnError: Middleware = {
    async onResponse({ response }) {
      if (!response.ok) {
        const body = await response
          .clone()
          .json()
          .catch(() => null);
        throw new AttendanceApiError(response.status, body);
      }
      return undefined;
    },
  };
  client.use(throwOnError);
  return client;
}
```

- [ ] **Step 6: Run** `npm test && npm run typecheck && npm run build` → 3 tests pass, no type errors, `dist/index.js` and `dist/index.d.ts` exist.

- [ ] **Step 7: README** — `packages/sdk/README.md`:
````markdown
# @attendance/sdk

Typed client for the attendance API (django-attendance). Server-side use only: it carries an API key.

```ts
import { createAttendanceClient } from "@attendance/sdk";

const attendance = createAttendanceClient({
  baseUrl: process.env.ATTENDANCE_URL!, // e.g. https://attendance.example.org/attendance
  apiKey: process.env.ATTENDANCE_KEY!,  // host-scope key
});

const { data } = await attendance.GET("/daily-records/", { params: { query: { date: "2026-12-01" } } });
await attendance.PUT("/people/by-external-id/{external_id}/", {
  params: { path: { external_id: "staff-42" } },
  body: { name: "Ann Wanjiru", department: "Lab" },
});
```

Regenerate after API changes: `npm run schema && npm run generate`.
````

- [ ] **Step 8: Commit**
```bash
git add tests/sdk_settings.py packages/sdk
git commit -m "feat: add typed TypeScript SDK generated from the attendance OpenAPI schema"
```

Add `packages/sdk/node_modules/` and `packages/sdk/dist/` are covered by the root `.gitignore` (`node_modules/`, `dist/`).
