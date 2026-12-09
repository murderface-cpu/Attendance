from django.apps import AppConfig


class AttendanceConfig(AppConfig):
    name = "attendance"
    verbose_name = "Attendance"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        try:
            from . import openapi  # noqa: F401  registers the OpenAPI auth extension
        except ImportError:  # drf-spectacular not installed
            pass
