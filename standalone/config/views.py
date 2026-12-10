import secrets
from io import StringIO

from django.conf import settings
from django.core.management import call_command
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def index(request):
    return JsonResponse({"service": "attendance", "api": "/attendance/", "docs": "/docs/", "schema": "/schema/"})


@require_GET
def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


@require_GET
def recompute_daily(request):
    """Nightly job, called by Vercel Cron with "Authorization: Bearer $CRON_SECRET"."""
    expected = f"Bearer {settings.CRON_SECRET}"
    if not settings.CRON_SECRET or not secrets.compare_digest(request.headers.get("Authorization", ""), expected):
        return HttpResponseForbidden("forbidden")
    out = StringIO()
    call_command("recompute_daily", stdout=out)
    return JsonResponse({"ok": True, "log": out.getvalue().splitlines()})
