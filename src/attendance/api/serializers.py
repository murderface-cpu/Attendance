from django.utils import timezone
from rest_framework import serializers

from .. import conf
from ..models import DeviceJob


def localize(value, tenant):
    """Naive datetimes from devices are in the tenant's timezone."""
    if timezone.is_naive(value):
        return value.replace(tzinfo=tenant.tz)
    return value


class LocalDateTimeField(serializers.DateTimeField):
    """Keeps naive input naive. DRF's DateTimeField would make it aware in the *server*
    timezone (UTC), which is wrong for device clocks; views call localize() instead."""

    def enforce_timezone(self, value):
        return value


# --- Agent ---------------------------------------------------------------------

class AttendancePunchRecordSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=32)
    timestamp = LocalDateTimeField()
    punch = serializers.IntegerField(required=False, default=0)
    status = serializers.IntegerField(required=False, allow_null=True, default=None)


class AttendancePunchBatchSerializer(serializers.Serializer):
    device = serializers.CharField(max_length=64)
    records = serializers.ListField(child=serializers.DictField(), allow_empty=True)

    def validate_records(self, value):
        limit = conf.get("BATCH_MAX")
        if len(value) > limit:
            raise serializers.ValidationError(f"At most {limit} records per batch.")
        return value


class AttendanceBatchResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()
    duplicates = serializers.IntegerField()
    unmapped = serializers.IntegerField()
    errors = serializers.ListField(child=serializers.DictField())


class AttendanceHeartbeatUserSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=32)
    name = serializers.CharField(max_length=100, allow_blank=True, required=False, default="")


class AttendanceHeartbeatDeviceSerializer(serializers.Serializer):
    serial = serializers.CharField(max_length=64)
    name = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    ip = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    port = serializers.IntegerField(required=False, allow_null=True, default=None)
    online = serializers.BooleanField()
    device_time = LocalDateTimeField(required=False, allow_null=True, default=None)
    user_count = serializers.IntegerField(required=False, allow_null=True, default=None)
    record_count = serializers.IntegerField(required=False, allow_null=True, default=None)
    users = AttendanceHeartbeatUserSerializer(many=True, required=False)


class AttendanceHeartbeatSerializer(serializers.Serializer):
    agent_version = serializers.CharField(max_length=32, required=False, allow_blank=True)
    devices = AttendanceHeartbeatDeviceSerializer(many=True)


class AttendanceAgentJobSerializer(serializers.ModelSerializer):
    device = serializers.CharField(source="device.serial")

    class Meta:
        model = DeviceJob
        fields = ["id", "device", "kind", "payload"]


class AttendanceJobClaimSerializer(serializers.Serializer):
    devices = serializers.ListField(child=serializers.CharField(max_length=64), required=False)


class AttendanceJobCompleteSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    error = serializers.CharField(required=False, allow_blank=True, default="")
