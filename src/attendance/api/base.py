from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.pagination import PageNumberPagination

from .. import conf
from ..auth import ApiKeyAuthentication, resolve_tenant
from ..permissions import AgentScope


class AttendancePagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 500


class HostAPIMixin:
    """Auth, permissions and tenant for host endpoints, read from settings at request time."""

    pagination_class = AttendancePagination
    filter_backends = [DjangoFilterBackend]

    def get_authenticators(self):
        return [cls() for cls in conf.get("AUTH_CLASSES")]

    def get_permissions(self):
        return [cls() for cls in conf.get("PERMISSION_CLASSES")]

    @property
    def tenant(self):
        return resolve_tenant(self.request)


class AgentAPIMixin:
    def get_authenticators(self):
        return [ApiKeyAuthentication()]

    def get_permissions(self):
        return [AgentScope()]

    @property
    def tenant(self):
        return resolve_tenant(self.request)


class TenantModelViewSet(HostAPIMixin, viewsets.ModelViewSet):
    model = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.model.objects.none()
        return self.model.objects.filter(tenant=self.tenant)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if not getattr(self, "swagger_fake_view", False) and self.request is not None:
            context["tenant"] = self.tenant
        return context

    def perform_create(self, serializer):
        serializer.save(tenant=self.tenant)
