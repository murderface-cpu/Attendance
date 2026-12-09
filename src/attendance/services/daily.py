"""Glue between the engine and the database."""
from collections import defaultdict
from datetime import date, datetime, timedelta

from django.utils import timezone

from .. import conf
from ..engine import PunchIn, Rules, compute, day_bounds, punch_bounds, shift_window
from ..models import DailyRecord, Person, Punch
from .assignments import shift_for


def rules() -> Rules:
    return Rules(
        window_before=timedelta(minutes=conf.get("WINDOW_BEFORE_MIN")),
        window_after=timedelta(minutes=conf.get("WINDOW_AFTER_MIN")),
        trust_punch_type=conf.get("TRUST_PUNCH_TYPE"),
    )


def local_today(tenant) -> date:
    return timezone.now().astimezone(tenant.tz).date()


def recompute_day(person: Person, day: date, now: datetime | None = None) -> DailyRecord | None:
    existing = DailyRecord.objects.filter(person=person, date=day).first()
    if existing and existing.is_manual_override:
        return existing
    tenant = person.tenant
    r = rules()
    shift = shift_for(person, day)
    if shift:
        window = shift_window(day, shift.start_time, shift.end_time, tenant.tz, break_min=shift.break_min,
                              grace_late_min=shift.grace_late_min, grace_early_min=shift.grace_early_min)
        lo, hi = punch_bounds(window, r)
    else:
        window = None
        lo, hi = day_bounds(day, tenant.tz)
        hi = hi - timedelta(microseconds=1)
    punches = [PunchIn(p.timestamp, p.punch_type)
               for p in Punch.objects.filter(person=person, timestamp__gte=lo, timestamp__lte=hi)]
    if window is None and not punches:
        if existing:
            existing.delete()
        return None
    result = compute(window, punches, r, now or timezone.now())
    record, _ = DailyRecord.objects.update_or_create(
        person=person, date=day,
        defaults={
            "tenant": tenant, "shift": shift,
            "shift_start": window.start if window else None,
            "shift_end": window.end if window else None,
            "first_in": result.first_in, "last_out": result.last_out,
            "worked_min": result.worked_min, "late_min": result.late_min,
            "early_leave_min": result.early_leave_min, "overtime_min": result.overtime_min,
            "status": result.status,
        },
    )
    return record


def recompute_range(person: Person, start: date, end: date, now: datetime | None = None) -> None:
    day = start
    while day <= end:
        recompute_day(person, day, now)
        day += timedelta(days=1)


def recompute_recent(person: Person, start: date, end: date | None) -> None:
    """Recompute [start, end] clamped to the last RECOMPUTE_MAX_DAYS days, up to today."""
    today = local_today(person.tenant)
    earliest = today - timedelta(days=conf.get("RECOMPUTE_MAX_DAYS"))
    recompute_range(person, max(start, earliest), min(end or today, today))


def recompute_for_punches(punches) -> None:
    """Recompute the local day of each punch and the day before (overnight shifts)."""
    days: dict[Person, set[date]] = defaultdict(set)
    for p in punches:
        if p.person_id is None:
            continue
        local_day = p.timestamp.astimezone(p.person.tenant.tz).date()
        days[p.person] |= {local_day, local_day - timedelta(days=1)}
    for person, dates in days.items():
        for day in sorted(dates):
            recompute_day(person, day)


def ensure_day(tenant, day: date, now: datetime | None = None, force: bool = False) -> None:
    """Make sure every active person has an up-to-date record for `day`."""
    cutoff = timezone.now() - timedelta(seconds=conf.get("ENSURE_TTL_SECONDS"))
    fresh = set()
    if not force:
        fresh = set(DailyRecord.objects.filter(tenant=tenant, date=day, computed_at__gte=cutoff)
                    .values_list("person_id", flat=True))
    for person in Person.objects.filter(tenant=tenant, is_active=True).select_related("tenant"):
        if person.id not in fresh:
            recompute_day(person, day, now)
