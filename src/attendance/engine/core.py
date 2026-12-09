"""Daily attendance rules. Pure Python: no Django imports, so it is easy to test and reuse."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

OFF = "off"
SCHEDULED = "scheduled"
ABSENT = "absent"
ON_DUTY = "on_duty"
INCOMPLETE = "incomplete"
LATE = "late"
EARLY_LEAVE = "early_leave"
PRESENT = "present"
LEAVE = "leave"
HOLIDAY = "holiday"

COMPUTED_STATUSES = (OFF, SCHEDULED, ABSENT, ON_DUTY, INCOMPLETE, LATE, EARLY_LEAVE, PRESENT)
MANUAL_STATUSES = (LEAVE, HOLIDAY)
ALL_STATUSES = COMPUTED_STATUSES + MANUAL_STATUSES


@dataclass(frozen=True)
class ShiftWindow:
    start: datetime
    end: datetime
    break_min: int = 0
    grace_late_min: int = 0
    grace_early_min: int = 0

    @property
    def scheduled_min(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


@dataclass(frozen=True)
class Rules:
    window_before: timedelta = timedelta(hours=4)
    window_after: timedelta = timedelta(hours=6)
    trust_punch_type: bool = False


@dataclass(frozen=True)
class PunchIn:
    timestamp: datetime
    punch_type: str = "unknown"


@dataclass(frozen=True)
class DailyResult:
    status: str
    first_in: datetime | None = None
    last_out: datetime | None = None
    worked_min: int = 0
    late_min: int = 0
    early_leave_min: int = 0
    overtime_min: int = 0


def shift_window(day: date, start_time: time, end_time: time, tz: tzinfo, *,
                 break_min: int = 0, grace_late_min: int = 0, grace_early_min: int = 0) -> ShiftWindow:
    """The shift's real start and end on `day`. End <= start means it ends the next day."""
    start = datetime.combine(day, start_time, tzinfo=tz)
    end_day = day if end_time > start_time else day + timedelta(days=1)
    end = datetime.combine(end_day, end_time, tzinfo=tz)
    return ShiftWindow(start, end, break_min, grace_late_min, grace_early_min)


def punch_bounds(window: ShiftWindow, rules: Rules) -> tuple[datetime, datetime]:
    return window.start - rules.window_before, window.end + rules.window_after


def day_bounds(day: date, tz: tzinfo) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time.min, tzinfo=tz)
    return start, datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)


def _minutes(delta: timedelta) -> int:
    return max(0, int(delta.total_seconds() // 60))


def _pick(punches: list[PunchIn], rules: Rules) -> tuple[datetime, datetime | None]:
    ordered = sorted(punches, key=lambda p: p.timestamp)
    first, last = ordered[0], ordered[-1]
    if rules.trust_punch_type:
        ins = [p for p in ordered if p.punch_type == "in"]
        outs = [p for p in ordered if p.punch_type == "out"]
        first = ins[0] if ins else first
        last = outs[-1] if outs else last
    if last.timestamp <= first.timestamp:
        return first.timestamp, None
    return first.timestamp, last.timestamp


def compute(window: ShiftWindow | None, punches: list[PunchIn], rules: Rules, now: datetime) -> DailyResult:
    """One person's day. `window` is None on a day without a shift."""
    if window is None:
        if not punches:
            return DailyResult(OFF)
        first_in, last_out = _pick(punches, rules)
        worked = _minutes(last_out - first_in) if last_out else 0
        return DailyResult(OFF, first_in, last_out, worked_min=worked)

    lo, hi = punch_bounds(window, rules)
    inside = [p for p in punches if lo <= p.timestamp <= hi]
    grace_late = timedelta(minutes=window.grace_late_min)
    if not inside:
        return DailyResult(SCHEDULED if now < window.start + grace_late else ABSENT)

    first_in, last_out = _pick(inside, rules)
    late = _minutes(first_in - window.start) if first_in > window.start + grace_late else 0

    if last_out is None:
        if now <= hi:
            return DailyResult(LATE if late else ON_DUTY, first_in, None, late_min=late)
        return DailyResult(INCOMPLETE, first_in, None, late_min=late)

    worked = max(0, _minutes(last_out - first_in) - window.break_min)
    if now < window.end:
        return DailyResult(LATE if late else ON_DUTY, first_in, last_out, worked_min=worked, late_min=late)

    grace_early = timedelta(minutes=window.grace_early_min)
    early = _minutes(window.end - last_out) if last_out < window.end - grace_early else 0
    overtime = max(0, worked - (window.scheduled_min - window.break_min))
    status = LATE if late else EARLY_LEAVE if early else PRESENT
    return DailyResult(status, first_in, last_out, worked, late, early, overtime)
