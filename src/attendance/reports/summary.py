from datetime import date

from django.db.models import Count, Q, Sum

from ..engine import (ABSENT, EARLY_LEAVE, HOLIDAY, INCOMPLETE, LATE, LEAVE, OFF, ON_DUTY, PRESENT)
from ..models import DailyRecord

GROUP_FIELDS = {
    "person": {"person_id": "person_id", "external_id": "person__external_id", "name": "person__name",
               "department": "person__department"},
    "department": {"department": "person__department"},
}
METRICS = ["scheduled_days", "present_days", "late_days", "early_leave_days", "absent_days", "incomplete_days",
           "leave_days", "holiday_days", "worked_min", "late_min", "overtime_min"]
COLUMNS = {group: list(fields) + METRICS for group, fields in GROUP_FIELDS.items()}


def summarize(tenant, start: date, end: date, group: str = "person", department: str | None = None) -> list[dict]:
    fields = GROUP_FIELDS[group]
    qs = DailyRecord.objects.filter(tenant=tenant, date__gte=start, date__lte=end)
    if department:
        qs = qs.filter(person__department=department)
    rows = (
        qs.values(*fields.values())
        .annotate(
            scheduled_days=Count("id", filter=~Q(status=OFF)),
            present_days=Count("id", filter=Q(status__in=[PRESENT, LATE, EARLY_LEAVE, ON_DUTY])),
            late_days=Count("id", filter=Q(late_min__gt=0)),
            early_leave_days=Count("id", filter=Q(early_leave_min__gt=0)),
            absent_days=Count("id", filter=Q(status=ABSENT)),
            incomplete_days=Count("id", filter=Q(status=INCOMPLETE)),
            leave_days=Count("id", filter=Q(status=LEAVE)),
            holiday_days=Count("id", filter=Q(status=HOLIDAY)),
            worked_min=Sum("worked_min"),
            late_min=Sum("late_min"),
            overtime_min=Sum("overtime_min"),
        )
        .order_by(*fields.values())
    )
    out = []
    for row in rows:
        item = {name: row[source] for name, source in fields.items()}
        if "person_id" in item:
            item["person_id"] = str(item["person_id"])
        item.update({m: row[m] or 0 for m in METRICS})
        out.append(item)
    return out
