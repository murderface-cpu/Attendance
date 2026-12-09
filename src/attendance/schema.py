"""drf-spectacular settings that keep this app's enum names from colliding with a host's.

    SPECTACULAR_SETTINGS = {
        "ENUM_NAME_OVERRIDES": {**attendance.schema.ENUM_NAME_OVERRIDES, ...},
    }
"""
ENUM_NAME_OVERRIDES = {
    "AttendanceDailyStatusEnum": "attendance.models.STATUS_CHOICES",
    "AttendancePunchTypeEnum": "attendance.models.PUNCH_TYPE_CHOICES",
    "AttendancePunchSourceEnum": "attendance.models.PUNCH_SOURCE_CHOICES",
    "AttendanceJobKindEnum": "attendance.models.JOB_KIND_CHOICES",
    "AttendanceJobStatusEnum": "attendance.models.JOB_STATUS_CHOICES",
}
