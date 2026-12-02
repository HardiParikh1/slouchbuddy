import pytest

from slouchbuddy.nail_biting import (
    DWELL_SECONDS, HABIT_REPEAT_SECONDS, NailBitingTracker, face_reference, fingers_at_mouth, habit_or_default,
    repeat_seconds_for, sensitivity_or_default,
)

# A face: mouth at (0.5, 0.5), ears 0.2 apart, so the head is 0.2 wide.
REF = face_reference((0.48, 0.5), (0.52, 0.5), (0.4, 0.45), (0.6, 0.45))


def test_reference_is_the_mouth_centre_and_head_width():
    assert REF == pytest.approx((0.5, 0.5, 0.2))


def test_a_glitchy_tiny_head_gives_no_reference():
    assert face_reference((0.5, 0.5), (0.5, 0.5), (0.5, 0.45), (0.505, 0.45)) is None


def test_fingertip_at_the_mouth_counts_far_ones_do_not():
    assert fingers_at_mouth([(0.5, 0.53)], REF)
    assert not fingers_at_mouth([(0.8, 0.9)], REF)
    assert not fingers_at_mouth([], REF) and not fingers_at_mouth([(0.5, 0.5)], None)


def test_any_one_of_several_fingertips_is_enough():
    assert fingers_at_mouth([(0.9, 0.9), (0.1, 0.1), (0.52, 0.5)], REF)


def test_sensitivity_changes_how_close_counts():
    tip = [(0.5, 0.5 + 0.2 * 0.6)]  # 0.6 head-widths below the mouth
    assert not fingers_at_mouth(tip, REF, "low")
    assert not fingers_at_mouth(tip, REF, "medium")
    assert fingers_at_mouth(tip, REF, "high")
    near_tip = [(0.5, 0.5 + 0.2 * 0.4)]  # 0.4 head-widths
    assert not fingers_at_mouth(near_tip, REF, "low") and fingers_at_mouth(near_tip, REF, "medium")


def test_distance_is_relative_to_the_head_so_camera_distance_does_not_matter():
    big = face_reference((0.48, 0.5), (0.52, 0.5), (0.4, 0.45), (0.6, 0.45))  # head 0.2 wide (close to camera)
    small = face_reference((0.49, 0.5), (0.51, 0.5), (0.45, 0.45), (0.55, 0.45))  # head 0.1 wide (far away)
    for ref, width in ((big, 0.2), (small, 0.1)):
        assert fingers_at_mouth([(0.5, 0.5 + 0.4 * width)], ref)  # 0.4 head-widths away: at the mouth
        assert not fingers_at_mouth([(0.5, 0.5 + 0.9 * width)], ref)  # 0.9 head-widths away: not


def test_unknown_sensitivity_falls_back_to_medium():
    assert sensitivity_or_default("extreme") == "medium" and sensitivity_or_default("high") == "high"


class Clock:
    now = 500.0

    def __call__(self):
        return self.now


def feed(tracker, clock, seconds, near, step=0.25):
    fired = 0
    for _ in range(int(round(seconds / step))):
        clock.now += step
        fired += tracker.update(near)
    return fired


def test_alerts_only_after_fingers_stay_at_the_mouth():
    clock = Clock()
    t = NailBitingTracker(clock=clock)
    assert feed(t, clock, DWELL_SECONDS - 0.5, True) == 0
    assert feed(t, clock, 1.0, True) == 1


def test_a_quick_touch_never_alerts():
    clock = Clock()
    t = NailBitingTracker(clock=clock)
    for _ in range(20):
        assert feed(t, clock, 1.0, True) == 0  # a second at the mouth...
        assert feed(t, clock, 2.0, False) == 0  # ...then away: the count starts over


def test_a_missed_detection_does_not_restart_the_count():
    clock = Clock()
    t = NailBitingTracker(clock=clock)
    feed(t, clock, 1.25, True)
    feed(t, clock, 0.25, False)  # the hand tracker lost the fingers for a moment
    assert feed(t, clock, 1.0, True) == 1


def test_the_stronger_the_habit_the_more_often_you_are_reminded_while_the_hand_stays_up():
    counts = {}
    for habit in ("low", "medium", "high"):
        clock = Clock()
        t = NailBitingTracker(repeat_seconds=repeat_seconds_for(habit), clock=clock)
        counts[habit] = feed(t, clock, 60.0, True)  # a full minute with the hand at the mouth
    assert counts == {"low": 2, "medium": 4, "high": 12}
    assert HABIT_REPEAT_SECONDS == {"low": 45, "medium": 15, "high": 5}


def test_a_hand_that_comes_down_and_straight_back_up_is_not_let_off_sooner_than_the_interval():
    clock = Clock()
    t = NailBitingTracker(repeat_seconds=15, clock=clock)
    assert feed(t, clock, 3.0, True) == 1
    feed(t, clock, 2.0, False)
    assert feed(t, clock, 5.0, True) == 0  # only ~10 s since the last alert
    assert feed(t, clock, 8.0, True) == 1  # now past 15 s: reminded again

    clock2 = Clock()
    strong = NailBitingTracker(repeat_seconds=5, clock=clock2)
    assert feed(strong, clock2, 3.0, True) == 1
    feed(strong, clock2, 2.0, False)
    assert feed(strong, clock2, 3.0, True) == 1  # a high habit is reminded straight away


def test_the_interval_can_be_changed_while_running():
    clock = Clock()
    t = NailBitingTracker(repeat_seconds=45, clock=clock)
    assert feed(t, clock, 3.0, True) == 1
    t.repeat_seconds = 5  # the user switched to "high habit"
    assert feed(t, clock, 6.0, True) == 1


def test_unknown_habit_falls_back_to_medium():
    assert habit_or_default("extreme") == "medium" and habit_or_default("high") == "high"
    assert repeat_seconds_for(None) == 15


def test_reset_forgets_the_current_streak():
    clock = Clock()
    t = NailBitingTracker(clock=clock)
    feed(t, clock, 1.5, True)
    t.reset()
    assert feed(t, clock, 1.0, True) == 0
