from datetime import datetime

from slouchbuddy.notify_gate import PROFILES, NotificationGate, next_morning


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def make(profile="normal"):
    clock = Clock()
    return NotificationGate(profile, clock=clock), clock


def test_first_notification_is_allowed_then_rate_limited():
    gate, clock = make()
    gap = PROFILES["normal"].min_gap
    assert gate.allow("slouch")
    clock.now += gap - 1
    assert not gate.allow("praise")
    clock.now += 2
    assert gate.allow("praise")


def test_dropped_notifications_do_not_reset_the_gap():
    gate, clock = make()
    gap = PROFILES["normal"].min_gap
    assert gate.allow("slouch")
    for _ in range(3):
        clock.now += gap / 4
        assert not gate.allow("slouch")  # dropped
    clock.now += gap / 4
    assert gate.allow("slouch")  # a full gap after the last one actually shown


def test_important_kinds_break_through_the_gap():
    gate, clock = make()
    assert gate.allow("slouch")
    clock.now += 1
    assert gate.allow("break")
    assert gate.allow("system")
    assert gate.allow("nails")


def test_snooze_silences_everything_until_it_ends():
    gate, clock = make()
    gate.snooze(15 * 60)
    assert gate.snoozed_until is not None
    assert not gate.allow("slouch")
    assert not gate.allow("break")  # even important ones: the user asked for quiet
    clock.now += 15 * 60 + 1
    assert gate.snoozed_until is None
    assert gate.allow("slouch")


def test_resume_ends_a_snooze_early():
    gate, _ = make()
    gate.snooze(3600)
    gate.resume()
    assert gate.snoozed_until is None and gate.allow("slouch")


def test_snooze_until_tomorrow_is_next_8am():
    evening = datetime(2026, 12, 2, 21, 30).timestamp()
    assert datetime.fromtimestamp(next_morning(evening)) == datetime(2026, 12, 3, 8, 0)
    early = datetime(2026, 12, 2, 6, 0).timestamp()
    assert datetime.fromtimestamp(next_morning(early)) == datetime(2026, 12, 2, 8, 0)


def test_profiles_get_stricter_in_order():
    q, n, s = (PROFILES[k] for k in ("quiet", "normal", "strict"))
    assert q.min_gap > n.min_gap > s.min_gap
    assert q.slouch_after > n.slouch_after > s.slouch_after


def test_unknown_profile_falls_back_and_set_profile_validates():
    gate = NotificationGate("loud")
    assert gate.profile_name == "normal"
    try:
        gate.set_profile("loud")
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")
