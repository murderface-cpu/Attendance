from io import StringIO

import yaml  # PyYAML is a drf-spectacular dependency
from django.core.management import call_command


def test_schema_generates_without_warnings(capsys):
    out = StringIO()
    call_command("spectacular", "--validate", "--fail-on-warn", stdout=out)
    schema = yaml.safe_load(out.getvalue())
    names = set(schema["components"]["schemas"])
    assert {"AttendancePerson", "AttendanceDailyRecord", "AttendanceDailyStatusEnum"} <= names
    assert all(n.startswith(("Attendance", "Paginated", "Patched")) for n in names), sorted(names)
    assert "/attendance/daily-records/summary/" in schema["paths"]
