import uuid
from datetime import date
from zoneinfo import ZoneInfo

from django.db import models
from django.db.models import Q

from .engine import ALL_STATUSES

STATUS_CHOICES = [(s, s.replace("_", " ").capitalize()) for s in ALL_STATUSES]
PUNCH_TYPE_CHOICES = [("in", "In"), ("out", "Out"), ("unknown", "Unknown")]
PUNCH_SOURCE_CHOICES = [("device", "Device"), ("manual", "Manual")]
JOB_KIND_CHOICES = [("push_user", "Push user"), ("delete_user", "Delete user"), ("sync_time", "Sync time")]
JOB_STATUS_CHOICES = [("pending", "Pending"), ("claimed", "Claimed"), ("done", "Done"), ("failed", "Failed")]
API_KEY_SCOPE_CHOICES = [("host", "Host"), ("agent", "Agent")]
WEEKDAYS_ALL = 0b1111111  # bit 0 = Monday … bit 6 = Sunday


class Tenant(models.Model):
    """One facility/organisation. `external_id` is the host system's id for it."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    external_id = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=200)
    timezone = models.CharField(max_length=64, default="UTC")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class TenantOwned(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


class ApiKey(TenantOwned):
    HOST = "host"
    AGENT = "agent"

    name = models.CharField(max_length=100)
    prefix = models.CharField(max_length=16, unique=True)
    hashed_key = models.CharField(max_length=64)
    scope = models.CharField(max_length=10, choices=API_KEY_SCOPE_CHOICES)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.name} ({self.scope})"


class Person(TenantOwned):
    """A member of staff. `external_id` is the host system's id for them."""

    external_id = models.CharField(max_length=100)
    name = models.CharField(max_length=200)
    department = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["tenant", "external_id"], name="attendance_person_unique_external_id")]

    def __str__(self):
        return self.name


class Device(TenantOwned):
    serial = models.CharField(max_length=64)
    name = models.CharField(max_length=100)
    ip = models.CharField(max_length=64, blank=True)
    port = models.PositiveIntegerField(default=4370)
    location = models.CharField(max_length=200, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    clock_offset_s = models.IntegerField(null=True, blank=True)
    user_count = models.PositiveIntegerField(null=True, blank=True)
    record_count = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["tenant", "serial"], name="attendance_device_unique_serial")]

    def __str__(self):
        return f"{self.name} ({self.serial})"


class DeviceUser(TenantOwned):
    """A user enrolled on a device (pyzk `user_id`), optionally linked to a Person."""

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="users")
    device_user_id = models.CharField(max_length=32)
    name_on_device = models.CharField(max_length=100, blank=True)
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="device_users")

    class Meta:
        ordering = ["device_id", "device_user_id"]
        constraints = [models.UniqueConstraint(fields=["device", "device_user_id"], name="attendance_device_user_unique")]


class Punch(TenantOwned):
    person = models.ForeignKey(Person, null=True, blank=True, on_delete=models.SET_NULL, related_name="punches")
    device = models.ForeignKey(Device, null=True, blank=True, on_delete=models.SET_NULL, related_name="punches")
    device_user_id = models.CharField(max_length=32, blank=True)
    timestamp = models.DateTimeField()
    punch_type = models.CharField(max_length=10, choices=PUNCH_TYPE_CHOICES, default="unknown")
    verify_method = models.IntegerField(null=True, blank=True)
    source = models.CharField(max_length=10, choices=PUNCH_SOURCE_CHOICES, default="device")
    note = models.CharField(max_length=500, blank=True)
    created_by = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        constraints = [
            models.UniqueConstraint(
                fields=["device", "device_user_id", "timestamp"],
                condition=Q(device__isnull=False),
                name="attendance_punch_unique_device_record",
            )
        ]
        indexes = [
            models.Index(fields=["tenant", "timestamp"], name="attendance_punch_tenant_ts"),
            models.Index(fields=["person", "timestamp"], name="attendance_punch_person_ts"),
        ]


class Shift(TenantOwned):
    name = models.CharField(max_length=100)
    start_time = models.TimeField()
    end_time = models.TimeField(help_text="Earlier than or equal to start_time means the shift ends the next day.")
    grace_late_min = models.PositiveSmallIntegerField(default=0)
    grace_early_min = models.PositiveSmallIntegerField(default=0)
    break_min = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["start_time", "name"]
        constraints = [models.UniqueConstraint(fields=["tenant", "name"], name="attendance_shift_unique_name")]

    def __str__(self):
        return self.name


class ShiftAssignment(TenantOwned):
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="assignments")
    shift = models.ForeignKey(Shift, on_delete=models.PROTECT, related_name="assignments")
    date_from = models.DateField()
    date_to = models.DateField(null=True, blank=True)
    weekdays = models.PositiveSmallIntegerField(default=WEEKDAYS_ALL, help_text="Bitmask, bit 0 = Monday.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date_from", "-created_at"]

    def covers(self, day: date) -> bool:
        if day < self.date_from or (self.date_to and day > self.date_to):
            return False
        return bool(self.weekdays & (1 << day.weekday()))


class DailyRecord(TenantOwned):
    person = models.ForeignKey(Person, on_delete=models.CASCADE, related_name="daily_records")
    date = models.DateField()
    shift = models.ForeignKey(Shift, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    shift_start = models.DateTimeField(null=True, blank=True)
    shift_end = models.DateTimeField(null=True, blank=True)
    first_in = models.DateTimeField(null=True, blank=True)
    last_out = models.DateTimeField(null=True, blank=True)
    worked_min = models.PositiveIntegerField(default=0)
    late_min = models.PositiveIntegerField(default=0)
    early_leave_min = models.PositiveIntegerField(default=0)
    overtime_min = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES)
    is_manual_override = models.BooleanField(default=False)
    override_note = models.CharField(max_length=500, blank=True)
    override_by = models.CharField(max_length=200, blank=True)
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "person__name"]
        constraints = [models.UniqueConstraint(fields=["person", "date"], name="attendance_daily_unique_person_date")]
        indexes = [models.Index(fields=["tenant", "date"], name="attendance_daily_tenant_date")]


class DeviceJob(TenantOwned):
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="jobs")
    kind = models.CharField(max_length=20, choices=JOB_KIND_CHOICES)
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=10, choices=JOB_STATUS_CHOICES, default="pending")
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    claimed_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["tenant", "status"], name="attendance_job_tenant_status")]
