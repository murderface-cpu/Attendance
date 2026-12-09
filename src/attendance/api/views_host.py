from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from ..models import Device, DeviceJob, DeviceUser, Person
from ..services.mapping import map_device_user
from . import serializers as s
from .base import HostAPIMixin, TenantModelViewSet
from .filters import DeviceUserFilter, PersonFilter


class PersonViewSet(TenantModelViewSet):
    model = Person
    serializer_class = s.AttendancePersonSerializer
    filterset_class = PersonFilter

    @extend_schema(request=s.AttendancePersonUpsertSerializer,
                   responses={200: s.AttendancePersonSerializer, 201: s.AttendancePersonSerializer})
    @action(detail=False, methods=["put"], url_path=r"by-external-id/(?P<external_id>[^/]+)")
    def upsert(self, request, external_id=None):
        instance = Person.objects.filter(tenant=self.tenant, external_id=external_id).first()
        body = s.AttendancePersonUpsertSerializer(instance, data=request.data, partial=instance is not None)
        body.is_valid(raise_exception=True)
        if instance is None:
            person = body.save(tenant=self.tenant, external_id=external_id)
            code = status.HTTP_201_CREATED
        else:
            person = body.save()
            code = status.HTTP_200_OK
        return Response(s.AttendancePersonSerializer(person, context=self.get_serializer_context()).data, status=code)


class DeviceViewSet(TenantModelViewSet):
    model = Device
    serializer_class = s.AttendanceDeviceSerializer

    @extend_schema(methods=["get"], responses=s.AttendanceDeviceJobSerializer(many=True))
    @extend_schema(methods=["post"], request=s.AttendanceDeviceJobSerializer,
                   responses={201: s.AttendanceDeviceJobSerializer})
    @action(detail=True, methods=["get", "post"])
    def jobs(self, request, pk=None):
        device = self.get_object()
        if request.method == "GET":
            qs = DeviceJob.objects.filter(device=device)
            page = self.paginate_queryset(qs)
            data = s.AttendanceDeviceJobSerializer(page, many=True).data
            return self.get_paginated_response(data)
        body = s.AttendanceDeviceJobSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        job = body.save(tenant=self.tenant, device=device)
        person_id = job.payload.get("person")
        if job.kind == "push_user" and person_id:
            du, _ = DeviceUser.objects.get_or_create(
                tenant=self.tenant, device=device, device_user_id=job.payload["user_id"],
                defaults={"name_on_device": job.payload["name"]})
            map_device_user(du, get_object_or_404(Person, pk=person_id, tenant=self.tenant))
        return Response(s.AttendanceDeviceJobSerializer(job).data, status=status.HTTP_201_CREATED)


class DeviceUserViewSet(HostAPIMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                        mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = s.AttendanceDeviceUserSerializer
    filterset_class = DeviceUserFilter
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeviceUser.objects.none()
        return DeviceUser.objects.filter(tenant=self.tenant).select_related("device", "person")

    def get_serializer_context(self):
        context = super().get_serializer_context()
        if not getattr(self, "swagger_fake_view", False) and self.request is not None:
            context["tenant"] = self.tenant
        return context

    def perform_update(self, serializer):
        instance = serializer.instance
        if "person" in serializer.validated_data:
            map_device_user(instance, serializer.validated_data["person"])
