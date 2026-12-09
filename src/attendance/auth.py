"""API keys and tenant resolution."""
import hashlib
import secrets

from django.utils import timezone
from rest_framework import authentication, exceptions

from . import conf
from .models import ApiKey, Tenant

KEY_PREFIX = "att"


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def generate_key(tenant: Tenant, name: str, scope: str) -> tuple[ApiKey, str]:
    """Creates a key and returns it with the raw value, which is shown once and never stored."""
    prefix = secrets.token_hex(4)
    raw = f"{KEY_PREFIX}_{prefix}_{secrets.token_urlsafe(32)}"
    key = ApiKey.objects.create(tenant=tenant, name=name, scope=scope, prefix=prefix, hashed_key=hash_key(raw))
    return key, raw


class ApiKeyPrincipal:
    """request.user for API-key requests."""

    is_authenticated = True
    is_anonymous = False
    pk = None

    def __init__(self, key: ApiKey):
        self.key = key

    def __str__(self):
        return f"api-key:{self.key.name}"


class ApiKeyAuthentication(authentication.BaseAuthentication):
    keyword = "Api-Key"

    def authenticate(self, request):
        header = authentication.get_authorization_header(request).decode(errors="ignore")
        if not header.startswith(self.keyword + " "):
            return None
        raw = header[len(self.keyword) + 1:].strip()
        parts = raw.split("_", 2)
        if len(parts) != 3 or parts[0] != KEY_PREFIX:
            raise exceptions.AuthenticationFailed("Malformed API key.")
        key = ApiKey.objects.select_related("tenant").filter(prefix=parts[1], revoked_at__isnull=True).first()
        if key is None or not secrets.compare_digest(key.hashed_key, hash_key(raw)):
            raise exceptions.AuthenticationFailed("Invalid API key.")
        ApiKey.objects.filter(pk=key.pk).update(last_used_at=timezone.now())
        return ApiKeyPrincipal(key), key

    def authenticate_header(self, request):
        return self.keyword


def tenant_from_api_key(request):
    key = getattr(request, "auth", None)
    return key.tenant if isinstance(key, ApiKey) else None


def tenant_from_header(request):
    """Tenant named by the TENANT_HEADER header (created on first use). The host's permission
    classes must check that the user may act for it."""
    value = request.headers.get(conf.get("TENANT_HEADER"))
    if not value:
        return None
    tenant, _ = Tenant.objects.get_or_create(
        external_id=value, defaults={"name": value, "timezone": conf.get("TENANT_DEFAULT_TIMEZONE")})
    return tenant


def resolve_tenant(request) -> Tenant:
    cached = getattr(request, "_attendance_tenant", None)
    if cached is not None:
        return cached
    tenant = tenant_from_api_key(request) or conf.get("TENANT_RESOLVER")(request)
    if tenant is None:
        raise exceptions.PermissionDenied("No tenant for this request.")
    request._attendance_tenant = tenant
    return tenant


def actor(request) -> str:
    """Who made the request, for audit fields."""
    user = getattr(request, "user", None)
    if user is None:
        return ""
    return str(user)[:200]
