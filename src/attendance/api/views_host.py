from datetime import timedelta

from django.db.models import Count, ProtectedError
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.fields import DateField
from rest_framework.response import Response

from ..auth import actor
from ..engine import ALL_STATUSES
from ..models import DailyRecord, Device, DeviceJob, DeviceUser, Person, Punch, Shift, ShiftAssignment
from ..services.daily import ensure_day, local_today, recompute_day, recompute_for_punches, recompute_recent
from ..services.mapping import map_device_user
from . import serializers as s
from .base import HostAPIMixin, TenantModelViewSet
from .filters import AssignmentFilter, DailyRecordFilter, DeviceUserFilter, PersonFilter, PunchFilter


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


class PunchViewSet(TenantModelViewSet):
    model = Punch
    serializer_class = s.AttendancePunchSerializer
    filterset_class = PunchFilter
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        return super().get_queryset().select_related("person", "device")

    def perform_create(self, serializer):
        punch = serializer.save(tenant=self.tenant, source="manual", created_by=actor(self.request))
        recompute_for_punches([punch])

    def perform_destroy(self, instance):
        if instance.source != "manual":
            raise ValidationError({"detail": "Only manual punches can be deleted."})
        person, ts = instance.person, instance.timestamp
        instance.delete()
        if person:
            # An unsaved stand-in so the deleted punch's days are recomputed.
            recompute_for_punches([Punch(person=person, timestamp=ts)])


class ShiftViewSet(TenantModelViewSet):
    model = Shift
    serializer_class = s.AttendanceShiftSerializer

    def perform_update(self, serializer):
        shift = serializer.save()
        for a in shift.assignments.select_related("person__tenant"):
            recompute_recent(a.person, a.date_from, a.date_to)

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise ValidationError({"detail": "This shift is assigned to people; remove the assignments first."})


class ShiftAssignmentViewSet(TenantModelViewSet):
    model = ShiftAssignment
    serializer_class = s.AttendanceShiftAssignmentSerializer
    filterset_class = AssignmentFilter

    def get_queryset(self):
        return super().get_queryset().select_related("person", "shift")

    def perform_create(self, serializer):
        a = serializer.save(tenant=self.tenant)
        recompute_recent(a.person, a.date_from, a.date_to)

    def perform_update(self, serializer):
        before = serializer.instance.date_from
        a = serializer.save()
        recompute_recent(a.person, min(before, a.date_from), None)

    def perform_destroy(self, instance):
        person, start, end = instance.person, instance.date_from, instance.date_to
        instance.delete()
        recompute_recent(person, start, end)


def _parse_date(value, name="date"):
    try:
        return DateField().to_internal_value(value)
    except ValidationError:
        raise ValidationError({name: ["Use YYYY-MM-DD."]})


class DailyRecordViewSet(HostAPIMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                         mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = s.AttendanceDailyRecordSerializer
    filterset_class = DailyRecordFilter
    http_method_names = ["get", "post", "patch", "head", "options"]  # no PUT; POST is for reset only

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DailyRecord.objects.none()
        return DailyRecord.objects.filter(tenant=self.tenant).select_related("person", "shift")

    def _ensure(self, day):
        today = local_today(self.tenant)
        if day in (today, today - timedelta(days=1)):
            ensure_day(self.tenant, day)

    def list(self, request, *args, **kwargs):
        if request.query_params.get("date"):
            self._ensure(_parse_date(request.query_params["date"]))
        return super().list(request, *args, **kwargs)

    @extend_schema(request=s.AttendanceDailyOverrideSerializer, responses=s.AttendanceDailyRecordSerializer)
    def partial_update(self, request, pk=None):
        record = self.get_object()
        body = s.AttendanceDailyOverrideSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        record.status = data["status"]
        if "first_in" in data:
            record.first_in = data["first_in"]
        if "last_out" in data:
            record.last_out = data["last_out"]
        if record.first_in and record.last_out:
            minutes = int((record.last_out - record.first_in).total_seconds() // 60)
            record.worked_min = max(0, minutes - (record.shift.break_min if record.shift else 0))
        record.is_manual_override = True
        record.override_note = data["note"]
        record.override_by = actor(request)
        record.save()
        return Response(s.AttendanceDailyRecordSerializer(record).data)

    @extend_schema(request=None, responses=s.AttendanceDailyRecordSerializer)
    @action(detail=True, methods=["post"])
    def reset(self, request, pk=None):
        record = self.get_object()
        record.is_manual_override = False
        record.override_note = ""
        record.override_by = ""
        record.save()
        fresh = recompute_day(record.person, record.date)
        if fresh is None:
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response(s.AttendanceDailyRecordSerializer(fresh).data)

    @extend_schema(parameters=[OpenApiParameter("date", str, required=True)],
                   responses=s.AttendanceDailySummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request):
        day = _parse_date(request.query_params.get("date", ""))
        self._ensure(day)
        rows = (DailyRecord.objects.filter(tenant=self.tenant, date=day)
                .values("status").annotate(n=Count("id")))
        counts = {st: 0 for st in ALL_STATUSES}
        for row in rows:
            counts[row["status"]] = row["n"]
        return Response({"date": day, "counts": counts, "total": sum(counts.values())})
