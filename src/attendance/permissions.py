from rest_framework.permissions import BasePermission

from .models import ApiKey


class HostScope(BasePermission):
    """Host endpoints: a host API key, or any user the host's auth classes authenticated."""

    def has_permission(self, request, view):
        key = request.auth
        if isinstance(key, ApiKey):
            return key.scope == ApiKey.HOST
        return bool(request.user and request.user.is_authenticated)


class AgentScope(BasePermission):
    def has_permission(self, request, view):
        key = request.auth
        return isinstance(key, ApiKey) and key.scope == ApiKey.AGENT
