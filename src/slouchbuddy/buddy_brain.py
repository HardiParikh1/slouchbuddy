"""The buddy's personality: turns monitor status into a mood and the occasional comment.

Pure logic with an injectable clock (no GUI), so it is unit-tested without a display.
"""
import time
from dataclasses import dataclass
from typing import Optional

from slouchbuddy.notify_gate import PROFILES, DEFAULT_PROFILE

# Moods the character can draw.
HAPPY, SLOUCHING, WORRIED, CURIOUS, SLEEPING, COFFEE = (
    "happy", "slouching", "worried", "curious", "sleeping", "coffee",
)

# One hint per detected issue (checked in this order), matched against the reasons text.
ISSUE_HINTS = [
    ("level with shoulders", "Whoa, head up! Your head is down at shoulder level."),
    ("shoulders", "Shoulders are uneven. Level them out."),
    ("head forward", "Chin back, you're craning toward the screen."),
    ("screen distance", "A bit close to the screen. Lean back."),
    ("head tilt", "Your head is tilting. Straighten up."),
]
GENERIC_SLOUCH = "Posture check! Sit up tall."

# How chatty the buddy is (slouch_after, slouch_repeat, praise_cooldown) comes from the
# notification profile (Quiet / Normal / Strict); see notify_gate.PROFILES.
MIN_BAD_SECONDS_FOR_PRAISE = 10
RECOVERY_SECONDS = 10  # posture must stay good this long before a slouch counts as over
SECONDS_BETWEEN_COMMENTS = 20
GOOD_STREAK_MILESTONES_MIN = (15, 30, 60, 120)


@dataclass
class BuddyView:
    mood: str
    message: Optional[str] = None  # a new comment to show now, else None
    alert: bool = False  # True when the comment is a real nudge (slouch, break): play the chime too
    kind: Optional[str] = None  # "slouch", "praise", "milestone", "break" or "system"; for the gate


class BuddyBrain:
    def __init__(self, clock=time.time, profile=None):
        self._clock = clock
        self.profile = profile or PROFILES[DEFAULT_PROFILE]
        self._bad_since = None
        self._recover_since = None
        self._warned = False  # a slouch comment was shown during the current bad streak
        self._last_praise = -1e9
        self._good_since = None
        self._last_comment = -1e9
        self._last_slouch_comment = -1e9
        self._milestones_said = set()
        self._break_said = False
        self._camera_said = False
        self._uncalibrated_said = False

    def _say(self, text, now, force=False):
        if not force and now - self._last_comment < SECONDS_BETWEEN_COMMENTS:
            return None
        self._last_comment = now
        return text

    def update(self, status):
        now = self._clock()

        if status is None:
            return BuddyView(SLEEPING)

        state = status.get("state")
        overdue = bool(status.get("break_overdue"))

        if state == "paused":
            self._reset_streaks()
            return BuddyView(SLEEPING)

        if state == "camera_error":
            self._reset_streaks()
            msg = None
            if not self._camera_said:
                self._camera_said = True
                msg = self._say("I can't see you. Check the camera permission?", now, force=True)
            return BuddyView(WORRIED, msg, kind="system" if msg else None)
        self._camera_said = False

        if state == "uncalibrated":
            msg = None
            if not self._uncalibrated_said:
                self._uncalibrated_said = True
                msg = self._say("Sit up nice and tall, then choose Calibrate from my menu.", now, force=True)
            return BuddyView(CURIOUS, msg, kind="system" if msg else None)

        if state == "no_pose":
            self._reset_streaks()
            return BuddyView(COFFEE if overdue else CURIOUS)

        if overdue and not self._break_said:
            self._break_said = True
            msg = self._say("Time for a break! Stand up and stretch.", now, force=True)
            return BuddyView(COFFEE, msg, alert=bool(msg), kind="break" if msg else None)
        if not overdue:
            self._break_said = False

        if state == "bad":
            self._recover_since = None
            self._good_since = None
            self._milestones_said.clear()
            if self._bad_since is None:
                self._bad_since = now
            bad_for = now - self._bad_since

            msg = None
            if (
                bad_for >= self.profile.slouch_after
                and now - self._last_slouch_comment >= self.profile.slouch_repeat
            ):
                msg = self._say(self._slouch_message(status.get("reasons")), now)
                if msg:
                    self._last_slouch_comment = now
                    self._warned = True
            return BuddyView(
                WORRIED if bad_for >= 30 else SLOUCHING, msg,
                alert=bool(msg), kind="slouch" if msg else None,
            )

        # state == "good"
        msg = None
        kind = None
        if self._bad_since is not None:
            # One good reading doesn't end a slouch: wait until posture has stayed good a while.
            if self._recover_since is None:
                self._recover_since = now
            if now - self._recover_since < RECOVERY_SECONDS:
                bad_for = now - self._bad_since
                return BuddyView(WORRIED if bad_for >= 30 else SLOUCHING)

            slouched_for = self._recover_since - self._bad_since
            if (
                self._warned
                and slouched_for >= MIN_BAD_SECONDS_FOR_PRAISE
                and now - self._last_praise >= self.profile.praise_cooldown
            ):
                msg = self._say("Nice, much better!", now, force=True)
                if msg:
                    self._last_praise = now
                    kind = "praise"
            self._bad_since = None
            self._recover_since = None
            self._warned = False
        if self._good_since is None:
            self._good_since = now
        good_minutes = (now - self._good_since) / 60
        for milestone in GOOD_STREAK_MILESTONES_MIN:
            if good_minutes >= milestone and milestone not in self._milestones_said:
                self._milestones_said.add(milestone)
                if now - self._last_praise >= self.profile.praise_cooldown:
                    said = self._say(f"{milestone} minutes of great posture. Keep it up!", now)
                    if said:
                        self._last_praise = now
                        msg, kind = said, "milestone"
        return BuddyView(COFFEE if overdue else HAPPY, msg, kind=kind)

    def _reset_streaks(self):
        self._bad_since = None
        self._recover_since = None
        self._warned = False
        self._good_since = None
        self._milestones_said.clear()

    @staticmethod
    def _slouch_message(reasons):
        text = (reasons or "").lower()
        for key, hint in ISSUE_HINTS:
            if key in text:
                return hint
        return GENERIC_SLOUCH
