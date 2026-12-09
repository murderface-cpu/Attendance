from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .base import HostAPIMixin


class WhoAmIView(HostAPIMixin, APIView):
    @extend_schema(responses=inline_serializer("AttendanceWhoAmI", {
        "tenant": inline_serializer("AttendanceTenantRef", {
            "id": serializers.UUIDField(), "external_id": serializers.CharField(),
            "name": serializers.CharField(), "timezone": serializers.CharField(),
        }),
        "caller": serializers.CharField(),
    }))
    def get(self, request):
        t = self.tenant
        return Response({
            "tenant": {"id": str(t.id), "external_id": t.external_id, "name": t.name, "timezone": t.timezone},
            "caller": str(request.user),
        })
