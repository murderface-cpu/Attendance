from datetime import timedelta

from django.utils import timezone
from rest_framework import serializers

from .. import conf
from ..models import (
    STATUS_CHOICES, DailyRecord, Device, DeviceJob, DeviceUser, Person, Punch, Shift, ShiftAssignment,
)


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


# --- Host: punches, shifts, assignments ------------------------------------------

class AttendancePunchSerializer(serializers.ModelSerializer):
    # Nullable in responses (device punches from unlinked users); required when creating.
    person = TenantScopedPKField(queryset=Person.objects.all(), allow_null=True)
    person_name = serializers.CharField(source="person.name", read_only=True, default=None)
    device_name = serializers.CharField(source="device.name", read_only=True, default=None)

    class Meta:
        model = Punch
        fields = ["id", "person", "person_name", "device", "device_name", "device_user_id", "timestamp",
                  "punch_type", "verify_method", "source", "note", "created_by", "created_at"]
        read_only_fields = ["device", "device_user_id", "verify_method", "source", "created_by", "created_at"]

    def validate_person(self, value):
        if value is None:
            raise serializers.ValidationError("Choose who this punch is for.")
        return value


class AttendanceShiftSerializer(serializers.ModelSerializer):
    is_overnight = serializers.SerializerMethodField()

    class Meta:
        model = Shift
        fields = ["id", "name", "start_time", "end_time", "grace_late_min", "grace_early_min", "break_min",
                  "is_overnight"]

    def get_is_overnight(self, obj) -> bool:
        return obj.end_time <= obj.start_time

    def validate_name(self, value):
        qs = Shift.objects.filter(tenant=self.context["tenant"], name=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A shift with this name already exists.")
        return value


class AttendanceShiftAssignmentSerializer(serializers.ModelSerializer):
    person = TenantScopedPKField(queryset=Person.objects.all())
    shift = TenantScopedPKField(queryset=Shift.objects.all())
    person_name = serializers.CharField(source="person.name", read_only=True)
    shift_name = serializers.CharField(source="shift.name", read_only=True)

    class Meta:
        model = ShiftAssignment
        fields = ["id", "person", "person_name", "shift", "shift_name", "date_from", "date_to", "weekdays",
                  "created_at"]
        read_only_fields = ["created_at"]

    def validate_weekdays(self, value):
        if not 1 <= value <= 127:
            raise serializers.ValidationError("Pick at least one weekday (bitmask 1-127, bit 0 = Monday).")
        return value

    def validate(self, attrs):
        start = attrs.get("date_from", getattr(self.instance, "date_from", None))
        end = attrs.get("date_to", getattr(self.instance, "date_to", None))
        if start and end and end < start:
            raise serializers.ValidationError({"date_to": ["Must be on or after date_from."]})
        return attrs


# --- Host: daily records ----------------------------------------------------------

class AttendanceDailyRecordSerializer(serializers.ModelSerializer):
    person_name = serializers.CharField(source="person.name", read_only=True)
    person_external_id = serializers.CharField(source="person.external_id", read_only=True)
    department = serializers.CharField(source="person.department", read_only=True)
    shift_name = serializers.CharField(source="shift.name", read_only=True, default=None)

    class Meta:
        model = DailyRecord
        fields = ["id", "person", "person_name", "person_external_id", "department", "date", "shift",
                  "shift_name", "shift_start", "shift_end", "first_in", "last_out", "worked_min", "late_min",
                  "early_leave_min", "overtime_min", "status", "is_manual_override", "override_note",
                  "override_by", "computed_at"]
        read_only_fields = fields


class AttendanceDailyOverrideSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=STATUS_CHOICES)
    first_in = serializers.DateTimeField(required=False, allow_null=True)
    last_out = serializers.DateTimeField(required=False, allow_null=True)
    note = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")

    def validate(self, attrs):
        if attrs.get("first_in") and attrs.get("last_out") and attrs["last_out"] <= attrs["first_in"]:
            raise serializers.ValidationError({"last_out": ["Must be after first_in."]})
        return attrs


class AttendanceDailySummarySerializer(serializers.Serializer):
    date = serializers.DateField()
    counts = serializers.DictField(child=serializers.IntegerField())
    total = serializers.IntegerField()
