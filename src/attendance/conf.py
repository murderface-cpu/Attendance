"""Settings for the attendance app, read from settings.ATTENDANCE with defaults.

Values are read on every call so tests and hosts can override them at runtime.
"""
from typing import Any

from django.conf import settings
from django.utils.module_loading import import_string

DEFAULTS: dict[str, Any] = {
    # Authentication classes for host endpoints (agent endpoints always use API keys).
    "AUTH_CLASSES": ["attendance.auth.ApiKeyAuthentication"],
    # Permission classes for host endpoints.
    "PERMISSION_CLASSES": ["attendance.permissions.HostScope"],
    # fn(request) -> Tenant | None, used when the caller did not authenticate with an API key.
    "TENANT_RESOLVER": "attendance.auth.tenant_from_api_key",
    # Header read by attendance.auth.tenant_from_header.
    "TENANT_HEADER": "X-Facility-ID",
    # Timezone given to tenants that tenant_from_header creates on first use.
    "TENANT_DEFAULT_TIMEZONE": "UTC",
    # Punch window around a shift, in minutes.
    "WINDOW_BEFORE_MIN": 240,
    "WINDOW_AFTER_MIN": 360,
    # Use the device's in/out flag to pick first-in and last-out.
    "TRUST_PUNCH_TYPE": False,
    # A device is offline when its last heartbeat is older than this.
    "OFFLINE_AFTER_SECONDS": 180,
    # Above this many seconds of device clock offset, the UI warns.
    "CLOCK_DRIFT_WARN_SECONDS": 120,
    # A claimed job not completed within this many seconds can be claimed again.
    "JOB_RECLAIM_SECONDS": 600,
    # Shift/assignment/mapping changes recompute at most this many past days.
    "RECOMPUTE_MAX_DAYS": 62,
    # Records younger than this are not recomputed by ensure_day.
    "ENSURE_TTL_SECONDS": 60,
    # Maximum records per punches/batch request.
    "BATCH_MAX": 500,
    # Maximum days in one report.
    "REPORT_MAX_DAYS": 366,
}

_IMPORT_STRINGS = {"AUTH_CLASSES", "PERMISSION_CLASSES", "TENANT_RESOLVER"}


def _resolve(value: Any) -> Any:
    return import_string(value) if isinstance(value, str) else value


def get(name: str) -> Any:
    if name not in DEFAULTS:
        raise KeyError(f"Unknown ATTENDANCE setting: {name}")
    value = getattr(settings, "ATTENDANCE", {}).get(name, DEFAULTS[name])
    if name in _IMPORT_STRINGS:
        if isinstance(value, (list, tuple)):
            return [_resolve(v) for v in value]
        return _resolve(value)
    return value
