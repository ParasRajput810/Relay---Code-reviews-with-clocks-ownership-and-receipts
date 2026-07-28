"""Working-time SLA clock.

The rules this module encodes, agreed with the team:

* The SLA window is configurable per sprint (24 / 48 / 72 hours).
* The clock runs continuously through weekday nights - a review raised at
  9pm Tuesday keeps burning through the night.
* The clock **freezes** on non-working days (weekends by default) and on any
  date in the sprint's holiday calendar. It resumes at 00:00 local time on
  the next working day.
* Day boundaries are evaluated in the *team's* timezone, not UTC. "End of
  Friday" means end of Friday where the team sits.

Everything here is pure and side-effect free so it can be unit tested
without a database. All datetimes crossing the boundary are timezone-aware
UTC; conversion to local time happens internally.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

SECONDS_PER_HOUR = 3600
_MAX_SCAN_DAYS = 400  # guard against pathological calendars


class SlaState(StrEnum):
    """Timer states, mirrored exactly by the frontend component."""

    FRESH = "fresh"          # more than 50% of the window remaining
    WARNING = "warning"      # 50% - 15% remaining
    CRITICAL = "critical"    # under 15% remaining
    PAUSED = "paused"        # clock frozen: weekend or holiday
    BREACHED = "breached"    # window exhausted
    RESCUED = "rescued"      # picked up voluntarily after someone's breach
    COMPLETED = "completed"  # review finished


WARNING_THRESHOLD = 0.50
CRITICAL_THRESHOLD = 0.15


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_utc(dt: datetime) -> datetime:
    """Coerce a naive datetime to UTC.

    Postgres round-trips `timestamptz` as aware, but SQLite (used in dev and
    tests) hands back naive values. Rather than let that difference reach the
    arithmetic, every public entry point normalises here. A naive value is
    always UTC by convention - nothing in this system stores local time.
    """
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


@dataclass(frozen=True, slots=True)
class WorkCalendar:
    """Defines which wall-clock time counts toward an SLA."""

    working_days: frozenset[int] = frozenset({0, 1, 2, 3, 4})  # Mon-Fri
    holidays: frozenset[date] = field(default_factory=frozenset)
    tz: str = "UTC"

    @property
    def zone(self) -> ZoneInfo:
        """The team's timezone, falling back to UTC if it cannot be resolved.

        A sprint carries whatever timezone string an admin typed. Letting an
        unrecognised one raise would abort an entire sync - every clock in
        the sprint stops because of one bad field. Falling back keeps the
        sprint moving; the deadlines are simply computed in UTC until the
        value is corrected.
        """
        try:
            return ZoneInfo(self.tz)
        except Exception:  # noqa: BLE001 - ZoneInfoNotFoundError and friends
            log.warning("Unknown timezone %r; falling back to UTC", self.tz)
            return ZoneInfo("UTC")

    @classmethod
    def build(
        cls,
        working_days: list[int] | None = None,
        holidays: list[date] | None = None,
        tz: str = "UTC",
    ) -> WorkCalendar:
        return cls(
            working_days=frozenset(working_days if working_days is not None else [0, 1, 2, 3, 4]),
            holidays=frozenset(holidays or []),
            tz=tz,
        )

    def is_working_date(self, d: date) -> bool:
        return d.weekday() in self.working_days and d not in self.holidays

    def to_local(self, dt: datetime) -> datetime:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(self.zone)

    def to_utc(self, dt: datetime) -> datetime:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.zone)
        return dt.astimezone(UTC)

    def is_working_moment(self, dt: datetime) -> bool:
        return self.is_working_date(self.to_local(dt).date())


def _local_midnight_after(local_dt: datetime, cal: WorkCalendar) -> datetime:
    """First instant of the next local day."""
    next_day = local_dt.date() + timedelta(days=1)
    return datetime.combine(next_day, datetime.min.time(), tzinfo=cal.zone)


def working_seconds_between(start: datetime, end: datetime, cal: WorkCalendar) -> int:
    """Seconds elapsed between two instants that fall on working days.

    Non-working days contribute zero. Partial days at either edge are
    counted precisely.
    """
    start, end = ensure_utc(start), ensure_utc(end)
    if end <= start:
        return 0

    local_start = cal.to_local(start)
    local_end = cal.to_local(end)

    total = 0
    cursor = local_start
    scanned = 0

    while cursor < local_end:
        scanned += 1
        if scanned > _MAX_SCAN_DAYS:
            raise RuntimeError("working_seconds_between: span exceeds scan guard")
        boundary = min(_local_midnight_after(cursor, cal), local_end)
        if cal.is_working_date(cursor.date()):
            total += int((boundary - cursor).total_seconds())
        cursor = boundary

    return total


def next_working_moment(dt: datetime, cal: WorkCalendar) -> datetime:
    """The instant the clock next runs - `dt` itself if it already does."""
    local = cal.to_local(ensure_utc(dt))
    if cal.is_working_date(local.date()):
        return cal.to_utc(local)

    cursor = datetime.combine(local.date(), datetime.min.time(), tzinfo=cal.zone)
    for _ in range(_MAX_SCAN_DAYS):
        cursor += timedelta(days=1)
        if cal.is_working_date(cursor.date()):
            return cal.to_utc(cursor)
    raise RuntimeError("next_working_moment: no working day found within scan guard")


def add_working_seconds(start: datetime, seconds: int, cal: WorkCalendar) -> datetime:
    """The wall-clock instant reached after consuming `seconds` of SLA time."""
    if seconds < 0:
        raise ValueError("seconds must be non-negative")

    cursor = cal.to_local(next_working_moment(ensure_utc(start), cal))
    remaining = seconds
    scanned = 0

    while True:
        scanned += 1
        if scanned > _MAX_SCAN_DAYS:
            raise RuntimeError("add_working_seconds: exceeded scan guard")

        boundary = _local_midnight_after(cursor, cal)
        available = int((boundary - cursor).total_seconds())

        if remaining <= available:
            return cal.to_utc(cursor + timedelta(seconds=remaining))

        remaining -= available
        cursor = boundary
        while not cal.is_working_date(cursor.date()):
            cursor += timedelta(days=1)


def deadline_for(started_at: datetime, sla_hours: int, cal: WorkCalendar) -> datetime:
    """Wall-clock due date for a review - what the UI shows next to the countdown."""
    return add_working_seconds(started_at, sla_hours * SECONDS_PER_HOUR, cal)


@dataclass(slots=True)
class SlaSnapshot:
    """Everything the countdown component needs, computed server-side.

    The frontend renders this verbatim; it never recomputes SLA maths, which
    keeps client clock-skew out of a system where minutes decide points.
    """

    state: SlaState
    sla_hours: int
    elapsed_seconds: int
    remaining_seconds: int
    percent_remaining: float
    deadline: datetime
    is_paused: bool
    resumes_at: datetime | None
    breached: bool
    breached_at: datetime | None

    def as_dict(self) -> dict:
        return {
            "state": str(self.state),
            "sla_hours": self.sla_hours,
            "elapsed_seconds": self.elapsed_seconds,
            "remaining_seconds": self.remaining_seconds,
            "percent_remaining": round(self.percent_remaining, 4),
            "deadline": self.deadline.isoformat(),
            "is_paused": self.is_paused,
            "resumes_at": self.resumes_at.isoformat() if self.resumes_at else None,
            "breached": self.breached,
            "breached_at": self.breached_at.isoformat() if self.breached_at else None,
        }


def evaluate(
    started_at: datetime,
    sla_hours: int,
    cal: WorkCalendar,
    now: datetime | None = None,
    completed_at: datetime | None = None,
    rescued: bool = False,
) -> SlaSnapshot:
    """Compute the full SLA position for one review task."""
    now = ensure_utc(now or utcnow())
    started_at = ensure_utc(started_at)
    completed_at = ensure_utc(completed_at) if completed_at else None
    window = sla_hours * SECONDS_PER_HOUR
    reference = completed_at or now

    elapsed = working_seconds_between(started_at, reference, cal)
    remaining = window - elapsed
    pct = max(0.0, min(1.0, remaining / window)) if window else 0.0
    deadline = deadline_for(started_at, sla_hours, cal)
    breached = elapsed >= window
    breached_at = deadline if breached else None

    paused = completed_at is None and not cal.is_working_moment(now)
    resumes = next_working_moment(now, cal) if paused else None

    if completed_at is not None:
        state = SlaState.COMPLETED
    elif rescued:
        state = SlaState.RESCUED
    elif breached:
        state = SlaState.BREACHED
    elif paused:
        state = SlaState.PAUSED
    elif pct > WARNING_THRESHOLD:
        state = SlaState.FRESH
    elif pct > CRITICAL_THRESHOLD:
        state = SlaState.WARNING
    else:
        state = SlaState.CRITICAL

    return SlaSnapshot(
        state=state,
        sla_hours=sla_hours,
        elapsed_seconds=elapsed,
        remaining_seconds=max(0, remaining),
        percent_remaining=pct,
        deadline=deadline,
        is_paused=paused,
        resumes_at=resumes,
        breached=breached,
        breached_at=breached_at,
    )


def format_remaining(seconds: int) -> str:
    """Compact human form used on chips and rows: 18h, 4h 20m, 12m."""
    if seconds <= 0:
        return "0h"
    hours, rem = divmod(seconds, SECONDS_PER_HOUR)
    minutes = rem // 60
    if hours >= 10:
        return f"{hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m" if minutes else f"{hours}h"
    return f"{minutes}m"