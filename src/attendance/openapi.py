"""drf-spectacular extensions, loaded from AttendanceConfig.ready().

Kept apart from attendance.schema, which host settings import: importing drf-spectacular
while settings are still loading would freeze an empty SPECTACULAR_SETTINGS.
"""
from drf_spectacular.extensions import OpenApiAuthenticationExtension


class ApiKeyAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "attendance.auth.ApiKeyAuthentication"
    name = "AttendanceApiKey"

    def get_security_definition(self, auto_schema):
        return {"type": "apiKey", "in": "header", "name": "Authorization",
                "description": 'Send "Api-Key att_<prefix>_<secret>".'}
