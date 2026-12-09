from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .. import conf
from ..models import Device, DeviceJob, DeviceUser, Person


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


# --- Host: people and devices ---------------------------------------------------

class TenantScopedPKField(serializers.PrimaryKeyRelatedField):
    """A related id limited to the request's tenant."""

    def get_queryset(self):
        return super().get_queryset().filter(tenant=self.context["tenant"])


class AttendancePersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = ["id", "external_id", "name", "department", "is_active", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate_external_id(self, value):
        qs = Person.objects.filter(tenant=self.context["tenant"], external_id=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A person with this external_id already exists.")
        return value


class AttendancePersonUpsertSerializer(serializers.ModelSerializer):
    class Meta:
        model = Person
        fields = ["name", "department", "is_active"]
        extra_kwargs = {"department": {"required": False}, "is_active": {"required": False}}


class AttendanceDeviceSerializer(serializers.ModelSerializer):
    is_online = serializers.SerializerMethodField()
    clock_drift_warning = serializers.SerializerMethodField()
    unmapped_users = serializers.SerializerMethodField()

    class Meta:
        model = Device
        fields = ["id", "serial", "name", "ip", "port", "location", "last_seen_at", "last_sync_at",
                  "clock_offset_s", "user_count", "record_count", "is_online", "clock_drift_warning",
                  "unmapped_users"]
        read_only_fields = ["last_seen_at", "last_sync_at", "clock_offset_s", "user_count", "record_count"]

    def get_is_online(self, obj) -> bool:
        if obj.last_seen_at is None:
            return False
        return timezone.now() - obj.last_seen_at <= timedelta(seconds=conf.get("OFFLINE_AFTER_SECONDS"))

    def get_clock_drift_warning(self, obj) -> bool:
        return obj.clock_offset_s is not None and abs(obj.clock_offset_s) > conf.get("CLOCK_DRIFT_WARN_SECONDS")

    def get_unmapped_users(self, obj) -> int:
        return obj.users.filter(person__isnull=True).count()

    def validate_serial(self, value):
        qs = Device.objects.filter(tenant=self.context["tenant"], serial=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A device with this serial already exists.")
        return value


class AttendanceDeviceUserSerializer(serializers.ModelSerializer):
    person = TenantScopedPKField(queryset=Person.objects.all(), allow_null=True, required=False)
    person_name = serializers.CharField(source="person.name", read_only=True, default=None)
    device_name = serializers.CharField(source="device.name", read_only=True)

    class Meta:
        model = DeviceUser
        fields = ["id", "device", "device_name", "device_user_id", "name_on_device", "person", "person_name"]
        read_only_fields = ["device", "device_user_id", "name_on_device"]


class AttendancePushUserPayloadSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=9)
    name = serializers.CharField(max_length=24)
    privilege = serializers.IntegerField(required=False, default=0)
    password = serializers.CharField(required=False, allow_blank=True, default="", max_length=8)
    card = serializers.IntegerField(required=False, default=0)
    person = serializers.UUIDField(required=False, allow_null=True, default=None)


class AttendanceDeleteUserPayloadSerializer(serializers.Serializer):
    user_id = serializers.CharField(max_length=9)


PAYLOADS = {
    "push_user": AttendancePushUserPayloadSerializer,
    "delete_user": AttendanceDeleteUserPayloadSerializer,
    "sync_time": None,
}


class AttendanceDeviceJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceJob
        fields = ["id", "kind", "payload", "status", "error", "created_at", "claimed_at", "finished_at"]
        read_only_fields = ["status", "error", "created_at", "claimed_at", "finished_at"]

    def validate(self, attrs):
        payload_cls = PAYLOADS[attrs["kind"]]
        if payload_cls is None:
            attrs["payload"] = {}
            return attrs
        payload = payload_cls(data=attrs.get("payload") or {})
        if not payload.is_valid():
            raise serializers.ValidationError({"payload": payload.errors})
        data = dict(payload.validated_data)
        if data.get("person"):
            if not Person.objects.filter(tenant=self.context["tenant"], pk=data["person"]).exists():
                raise serializers.ValidationError({"payload": {"person": ["Unknown person."]}})
            data["person"] = str(data["person"])
        attrs["payload"] = data
        return attrs
