from datetime import date

from django.db.models import Q

from ..models import Shift, ShiftAssignment


def shift_for(person, day: date) -> Shift | None:
    """The shift of the newest assignment that covers `day` (date range and weekday)."""
    candidates = (
        ShiftAssignment.objects.filter(person=person, date_from__lte=day)
        .filter(Q(date_to__isnull=True) | Q(date_to__gte=day))
        .select_related("shift")
        .order_by("-date_from", "-created_at")
    )
    for assignment in candidates:
        if assignment.covers(day):
            return assignment.shift
    return None
