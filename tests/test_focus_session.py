from slouchbuddy.focus_session import (
    BREAK, FOCUS, IDLE, BREAK_END, BREAK_EXPIRED, BREAK_START, FOCUS_START, STILL_HERE, FocusSession, clock_text, valid_minutes,
)


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def make(**kw):
    clock = Clock()
    return FocusSession(45, 10, clock=clock, **kw), clock


def run(session, clock, seconds, sees_nobody=False):
    events = []
    for _ in range(seconds):
        clock.now += 1
        events += session.tick(sees_nobody)
    return events


def start_break(session, clock):
    session.start()
    assert run(session, clock, 45 * 60) == [BREAK_START]
    assert session.state == BREAK


def test_idle_until_started_then_focus_counts_down():
    s, clock = make()
    assert s.state == IDLE and run(s, clock, 100) == []
    s.start()
    assert s.state == FOCUS and s.status_text() == "Focus: 45:00 left"
    run(s, clock, 60)
    assert s.status_text() == "Focus: 44:00 left" and s.title_suffix() == " · 44m"


def test_focus_ends_in_a_break():
    s, clock = make()
    start_break(s, clock)
    assert s.title_suffix() == " ☕ 10m"


def test_extend_adds_five_minutes_only_while_focusing():
    s, clock = make()
    s.extend()
    assert s.state == IDLE
    s.start()
    s.extend()
    assert run(s, clock, 45 * 60) == [] and s.state == FOCUS
    assert run(s, clock, 5 * 60) == [BREAK_START]


def test_break_clock_only_runs_while_the_chair_is_empty():
    s, clock = make()
    start_break(s, clock)
    run(s, clock, 5 * 60, sees_nobody=False)  # still at the desk
    assert s.break_remaining == 10 * 60
    run(s, clock, 5 * 60, sees_nobody=True)
    assert 4 * 60 + 50 <= s.break_remaining <= 5 * 60 + 15  # minus the short "are they really gone" delay


def test_a_brief_empty_frame_does_not_count_as_leaving():
    s, clock = make()
    start_break(s, clock)
    for _ in range(20):
        run(s, clock, 5, sees_nobody=True)
        run(s, clock, 1, sees_nobody=False)
    assert s.break_remaining == 10 * 60 and not s.away_now


def test_unknown_camera_state_does_not_count_as_away():
    s, clock = make()
    start_break(s, clock)
    run(s, clock, 5 * 60, sees_nobody=None)
    assert s.break_remaining == 10 * 60


def test_break_ends_after_enough_time_away_then_idle():
    s, clock = make()
    start_break(s, clock)
    events = run(s, clock, 10 * 60 + 15, sees_nobody=True)
    assert events == [BREAK_END] and s.state == IDLE


def test_auto_start_begins_the_next_focus_session():
    s, clock = make(auto_start=True)
    start_break(s, clock)
    events = run(s, clock, 10 * 60 + 15, sees_nobody=True)
    assert events == [BREAK_END, FOCUS_START] and s.state == FOCUS
    assert s.status_text().startswith("Focus: 44:")  # the new session is already running


def test_still_here_nudges_are_rate_limited_and_only_when_present():
    s, clock = make()
    start_break(s, clock)
    assert run(s, clock, 80) == []  # time to stand up
    events = run(s, clock, 10 + 180 * 2 - 5)
    assert events.count(STILL_HERE) == 2
    s2, clock2 = make()
    start_break(s2, clock2)
    assert STILL_HERE not in run(s2, clock2, 300, sees_nobody=True)


def test_break_that_never_completes_expires():
    s, clock = make()
    start_break(s, clock)
    events = run(s, clock, 31 * 60, sees_nobody=False)
    assert BREAK_EXPIRED in events and s.state == IDLE


def test_skip_break_and_stop():
    s, clock = make()
    start_break(s, clock)
    assert s.skip_break() == [] and s.state == IDLE
    s, clock = make(auto_start=True)
    start_break(s, clock)
    assert s.skip_break() == [FOCUS_START] and s.state == FOCUS
    s.stop()
    assert s.state == IDLE and s.skip_break() == []


def test_sleep_gap_does_not_count_as_time_away():
    s, clock = make()
    start_break(s, clock)
    run(s, clock, 20, sees_nobody=True)
    before = s.break_remaining
    clock.now += 600  # laptop slept for ten minutes
    s.tick(True)
    assert s.state == BREAK and s.break_remaining >= before - 1  # the gap isn't credited as time away


def test_break_that_outlasts_a_long_sleep_is_given_up():
    s, clock = make()
    start_break(s, clock)
    clock.now += 3600
    assert s.tick(True) == [BREAK_EXPIRED] and s.state == IDLE


def test_durations_come_from_settings_with_sane_fallbacks():
    s = FocusSession("x", 0)
    assert (s.focus_seconds, s.break_seconds) == (45 * 60, 10 * 60)
    s = FocusSession(25, 5)
    assert (s.focus_seconds, s.break_seconds) == (25 * 60, 5 * 60)


def test_messages_and_clock_text():
    s, clock = make()
    start_break(s, clock)
    assert "10 minutes" in s.message(BREAK_START)
    assert clock_text(63) == "1:03" and clock_text(0) == "0:00" and clock_text(-5) == "0:00"


# --- count up / count down, lengths -------------------------------------------------------

def test_count_up_shows_time_so_far_out_of_the_total():
    s, clock = make()
    s.start()
    run(s, clock, 12 * 60 + 50)
    assert s.status_text("up") == "Focus: 12:50 of 45:00"
    assert s.status_text("down") == "Focus: 32:10 left"
    assert s.title_suffix("up") == " · 12/45m" and s.title_suffix("down") == " · 33m"


def test_count_up_total_grows_when_extended():
    s, clock = make()
    s.start()
    s.extend()
    assert s.status_text("up") == "Focus: 0:00 of 50:00" and s.title_suffix("up") == " · 0/50m"


def test_break_count_up_counts_time_away_only():
    s, clock = make()
    start_break(s, clock)
    assert s.status_text("up") == "Break: step away to start the clock (0:00 of 10:00)"
    run(s, clock, 3 * 60 + 10, sees_nobody=True)
    assert s.status_text("up").startswith("Break: 3:0") and "of 10:00 away" in s.status_text("up")
    assert s.title_suffix("up") == " ☕ 3/10m"
    assert "left" in s.status_text("down")


def test_idle_shows_nothing_in_either_style():
    s, _ = make()
    assert s.title_suffix("up") == "" and s.title_suffix("down") == ""
    assert s.status_text("up") == s.status_text("down") == "Focus: no session running"


def test_clock_text_rounding_direction():
    assert clock_text(0.2) == "0:01" and clock_text(0.2, up=True) == "0:00"
    assert clock_text(65.9, up=True) == "1:05"


def test_changing_lengths_applies_to_the_next_session_only():
    s, clock = make()
    s.start()
    s.set_lengths(focus_minutes=25, break_minutes=5)
    assert s.status_text() == "Focus: 45:00 left"  # the running session keeps its length
    assert run(s, clock, 45 * 60) == [BREAK_START]
    s.set_lengths(break_minutes=20)
    assert run(s, clock, 5 * 60 + 15, sees_nobody=True) == [BREAK_END]  # this break stays 5 minutes
    s.start()
    assert s.status_text() == "Focus: 25:00 left"
    run(s, clock, 25 * 60)
    assert "20 minutes" in s.message(BREAK_START)


def test_custom_lengths_are_validated():
    assert valid_minutes(1) and valid_minutes(240) and not valid_minutes(0) and not valid_minutes(241)
    assert not valid_minutes(True) and not valid_minutes("45") and not valid_minutes(None)
    s, _ = make()
    s.set_lengths(focus_minutes=999, break_minutes=-3)
    assert (s.focus_seconds, s.break_seconds) == (45 * 60, 10 * 60)  # bad values are ignored
    s.set_lengths(focus_minutes=50)
    assert s.focus_seconds == 50 * 60
