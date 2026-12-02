from slouchbuddy.buddy_brain import (
    COFFEE, CURIOUS, GENERIC_SLOUCH, HAPPY, SLEEPING, SLOUCHING, WORRIED, BuddyBrain,
)
from slouchbuddy.notify_gate import PROFILES, Profile

# Fast, predictable pacing for tests: comment after 5 s, repeat after 120 s, no praise cooldown.
FAST = Profile(slouch_after=5, slouch_repeat=120, min_gap=0, praise_cooldown=0)


class Clock:
    now = 10_000.0

    def __call__(self):
        return self.now


def make():
    clock = Clock()
    return BuddyBrain(clock=clock, profile=FAST), clock


def good(**kw):
    return {"state": "good", "score": 95, **kw}


def bad(reasons="Head Tilt", **kw):
    return {"state": "bad", "score": 40, "reasons": reasons, **kw}


def test_basic_state_to_mood():
    brain, _ = make()
    assert brain.update(None).mood == SLEEPING
    assert brain.update({"state": "paused"}).mood == SLEEPING
    assert brain.update(good()).mood == HAPPY
    assert brain.update({"state": "no_pose"}).mood == CURIOUS
    assert brain.update({"state": "camera_error"}).mood == WORRIED


def test_no_comment_for_a_brief_slouch():
    brain, clock = make()
    brain.update(good())
    clock.now += 1
    view = brain.update(bad())
    assert view.mood == SLOUCHING and view.message is None


def test_comments_on_sustained_slouch_with_issue_specific_hint():
    brain, clock = make()
    brain.update(bad("Shoulders"))
    clock.now += 6
    view = brain.update(bad("Shoulders"))
    assert "shoulders" in view.message.lower()


def test_generic_message_when_reason_unknown():
    brain, clock = make()
    brain.update(bad(reasons=None))
    clock.now += 6
    assert brain.update(bad(reasons=None)).message == GENERIC_SLOUCH


def test_level_head_hint_beats_plain_shoulders_hint():
    brain, clock = make()
    brain.update(bad("Shoulders, Head Level With Shoulders"))
    clock.now += 6
    assert "head up" in brain.update(bad("Shoulders, Head Level With Shoulders")).message.lower()


def test_does_not_nag_repeatedly_during_one_slouch():
    brain, clock = make()
    brain.update(bad())
    clock.now += 6
    assert brain.update(bad()).message
    for _ in range(10):
        clock.now += 5
        assert brain.update(bad()).message is None
    clock.now += 100
    assert brain.update(bad()).message  # eventually reminds again


def test_gets_worried_after_a_long_slouch():
    brain, clock = make()
    brain.update(bad())
    clock.now += 31
    assert brain.update(bad()).mood == WORRIED


def slouch_until_warned(brain, clock):
    brain.update(bad())
    clock.now += 6
    assert brain.update(bad()).message  # the warning
    clock.now += 6


def test_praises_recovery_after_a_warned_slouch():
    brain, clock = make()
    slouch_until_warned(brain, clock)
    assert brain.update(good()).message is None  # one good reading is not recovery yet
    clock.now += 11
    view = brain.update(good())
    assert "better" in view.message.lower() and view.kind == "praise"


def test_no_praise_for_a_slouch_that_was_never_warned():
    brain, clock = make()
    brain.update(bad())
    clock.now += 3  # shorter than the comment delay: no warning was shown
    brain.update(bad())
    clock.now += 1
    brain.update(good())
    clock.now += 20
    assert brain.update(good()).message is None


def test_brief_good_reading_does_not_end_the_slouch():
    brain, clock = make()
    slouch_until_warned(brain, clock)
    brain.update(good())
    clock.now += 2
    assert brain.update(bad()).message is None  # still the same slouch: no second warning
    clock.now += 2
    assert brain.update(good()).message is None


def test_praise_has_a_cooldown():
    clock = Clock()
    brain = BuddyBrain(clock=clock, profile=Profile(5, 1, 0, 1200))
    praises = 0
    for _ in range(3):
        slouch_until_warned(brain, clock)
        brain.update(good())
        clock.now += 11
        if brain.update(good()).message:
            praises += 1
        clock.now += 60
    assert praises == 1


def test_quiet_profile_waits_longer_than_strict():
    for name, expect in (("quiet", False), ("strict", True)):
        clock = Clock()
        brain = BuddyBrain(clock=clock, profile=PROFILES[name])
        brain.update(bad())
        clock.now += 20
        assert bool(brain.update(bad()).message) is expect


def test_good_streak_milestone_announced_once():
    brain, clock = make()
    brain.update(good())
    clock.now += 15 * 60 + 1
    assert "15 minutes" in brain.update(good()).message
    clock.now += 30
    assert brain.update(good()).message is None


def test_break_reminder_once_then_coffee_mood():
    brain, clock = make()
    first = brain.update(good(break_overdue=True))
    assert first.mood == COFFEE and "break" in first.message.lower()
    clock.now += 60
    again = brain.update(good(break_overdue=True))
    assert again.mood == COFFEE and again.message is None


def test_uncalibrated_explains_calibration_once():
    brain, _ = make()
    first = brain.update({"state": "uncalibrated"})
    assert first.mood == CURIOUS and "Calibrate" in first.message
    assert brain.update({"state": "uncalibrated"}).message is None


def test_only_real_nudges_ask_for_the_alert_sound():
    # slouch comment -> sound
    brain, clock = make()
    brain.update(bad())
    clock.now += 6
    slouch = brain.update(bad())
    assert slouch.message and slouch.alert

    # praise, milestones and calibration prompts stay quiet
    brain, clock = make()
    slouch_until_warned(brain, clock)
    brain.update(good())
    clock.now += 11
    praise = brain.update(good())
    assert praise.message and not praise.alert

    brain, clock = make()
    brain.update(good())
    clock.now += 15 * 60 + 1
    milestone = brain.update(good())
    assert milestone.message and not milestone.alert

    brain, _ = make()
    assert not brain.update({"state": "uncalibrated"}).alert

    # break reminder -> sound
    brain, _ = make()
    assert brain.update(good(break_overdue=True)).alert
