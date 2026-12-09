from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ..models import Device, DeviceJob
from ..services.ingest import claim_jobs, ingest_batch, record_heartbeat
from . import serializers as s
from .base import AgentAPIMixin


class PunchBatchView(AgentAPIMixin, APIView):
    @extend_schema(request=s.AttendancePunchBatchSerializer, responses=s.AttendanceBatchResultSerializer)
    def post(self, request):
        batch = s.AttendancePunchBatchSerializer(data=request.data)
        batch.is_valid(raise_exception=True)
        tenant = self.tenant
        device = Device.objects.filter(tenant=tenant, serial=batch.validated_data["device"]).first()
        if device is None:
            return Response({"detail": "Unknown device; send a heartbeat first."}, status=status.HTTP_404_NOT_FOUND)
        good, errors = [], []
        for index, row in enumerate(batch.validated_data["records"]):
            rec = s.AttendancePunchRecordSerializer(data=row)
            if not rec.is_valid():
                errors.append({"index": index,
                               "errors": {k: [str(e) for e in v] for k, v in rec.errors.items()}})
                continue
            data = dict(rec.validated_data)
            data["timestamp"] = s.localize(data["timestamp"], tenant)
            good.append(data)
        result = ingest_batch(tenant, device, good)
        result.errors = errors
        return Response(result.as_dict())


class HeartbeatView(AgentAPIMixin, APIView):
    @extend_schema(request=s.AttendanceHeartbeatSerializer, responses={200: dict})
    def post(self, request):
        body = s.AttendanceHeartbeatSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        tenant = self.tenant
        devices = []
        for d in body.validated_data["devices"]:
            d = dict(d)
            if d.get("device_time"):
                d["device_time"] = s.localize(d["device_time"], tenant)
            devices.append(d)
        return Response({"devices": record_heartbeat(tenant, devices)})


class JobClaimView(AgentAPIMixin, APIView):
    @extend_schema(request=s.AttendanceJobClaimSerializer, responses=s.AttendanceAgentJobSerializer(many=True))
    def post(self, request):
        body = s.AttendanceJobClaimSerializer(data=request.data or {})
        body.is_valid(raise_exception=True)
        jobs = claim_jobs(self.tenant, body.validated_data.get("devices"))
        return Response(s.AttendanceAgentJobSerializer(jobs, many=True).data)


class JobCompleteView(AgentAPIMixin, APIView):
    @extend_schema(request=s.AttendanceJobCompleteSerializer, responses={204: None})
    def post(self, request, pk):
        job = get_object_or_404(DeviceJob, pk=pk, tenant=self.tenant)
        body = s.AttendanceJobCompleteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        job.status = "done" if body.validated_data["ok"] else "failed"
        job.error = body.validated_data["error"]
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at"])
        return Response(status=status.HTTP_204_NO_CONTENT)
