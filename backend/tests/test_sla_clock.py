from datetime import date, datetime, timedelta, timezone

import pytest

from app.services import sla_clock as clock

UTC = timezone.utc
CAL = clock.WorkCalendar.build(tz="UTC")


def dt(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=UTC)


FRIDAY_3PM = dt(2026, 7, 24, 15)


class TestWeekends:
    def test_friday_afternoon_is_due_monday(self):
        assert clock.deadline_for(FRIDAY_3PM, 24, CAL) == dt(2026, 7, 27, 15)

    def test_saturday_is_not_a_working_moment(self):
        assert not CAL.is_working_moment(dt(2026, 7, 25, 10))

    def test_clock_resumes_monday_midnight(self):
        assert clock.next_working_moment(dt(2026, 7, 25, 10), CAL) == dt(2026, 7, 27)

    def test_weekend_contributes_no_elapsed_time(self):
        elapsed = clock.working_seconds_between(FRIDAY_3PM, dt(2026, 7, 27, 9), CAL)
        assert elapsed == 18 * 3600

    def test_clock_runs_through_weekday_nights(self):
        elapsed = clock.working_seconds_between(dt(2026, 7, 21, 21), dt(2026, 7, 22, 9), CAL)
        assert elapsed == 12 * 3600

    def test_a_paused_review_cannot_breach(self):
        snap = clock.evaluate(FRIDAY_3PM, 24, CAL, now=dt(2026, 7, 25, 23))
        assert snap.state is clock.SlaState.PAUSED
        assert not snap.breached
        assert snap.resumes_at == dt(2026, 7, 27)


class TestHolidays:
    def test_holiday_pushes_the_deadline(self):
        cal = clock.WorkCalendar.build(holidays=[date(2026, 7, 27)], tz="UTC")
        assert clock.deadline_for(FRIDAY_3PM, 24, cal) == dt(2026, 7, 28, 15)

    def test_holiday_contributes_no_elapsed_time(self):
        cal = clock.WorkCalendar.build(holidays=[date(2026, 7, 22)], tz="UTC")
        elapsed = clock.working_seconds_between(dt(2026, 7, 21, 12), dt(2026, 7, 23, 12), cal)
        assert elapsed == 24 * 3600


class TestConfigurableWindows:
    @pytest.mark.parametrize(
        "hours,expected",
        [(24, dt(2026, 7, 23, 9)), (48, dt(2026, 7, 24, 9)), (72, dt(2026, 7, 27, 9))],
    )
    def test_windows_span_the_weekend_correctly(self, hours, expected):
        assert clock.deadline_for(dt(2026, 7, 22, 9), hours, CAL) == expected

    def test_states_are_proportional_not_absolute(self):
        start = dt(2026, 7, 21, 9)
        long_window = clock.evaluate(start, 72, CAL, now=start + timedelta(hours=12))
        short_window = clock.evaluate(start, 24, CAL, now=start + timedelta(hours=12))
        assert long_window.state is clock.SlaState.FRESH
        assert short_window.state is clock.SlaState.WARNING


class TestTimezone:
    def test_day_boundaries_use_the_team_timezone(self):
        kolkata = clock.WorkCalendar.build(tz="Asia/Kolkata")
        moment = dt(2026, 7, 24, 19, 0)
        assert CAL.is_working_moment(moment)
        assert not kolkata.is_working_moment(moment)


class TestNaiveDatetimes:
    def test_naive_input_is_treated_as_utc(self):
        naive = datetime(2026, 7, 24, 15)
        assert clock.deadline_for(naive, 24, CAL) == dt(2026, 7, 27, 15)


class TestFormatting:
    @pytest.mark.parametrize(
        "seconds,expected",
        [(0, "0h"), (600, "10m"), (4000, "1h 06m"), (65000, "18h")],
    )
    def test_compact_form(self, seconds, expected):
        assert clock.format_remaining(seconds) == expected