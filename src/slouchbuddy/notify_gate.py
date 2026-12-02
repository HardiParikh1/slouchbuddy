"""One gatekeeper for every notification, plus snooze and the Quiet/Normal/Strict profiles.

Pure logic with an injectable clock (no GUI), so it is unit-tested without a display.
"""
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

# Kinds that may break through the minimum gap: they are rare, or already rate-limited at the source
# (nail-biting alerts have their own cooldown), and they would be useless if another message just
# went out. Snooze still silences them: the user asked for quiet.
IMPORTANT_KINDS = {"break", "system", "nails"}

SNOOZE_MORNING_HOUR = 8  # "until tomorrow" means the next 8:00 am


@dataclass(frozen=True)
class Profile:
    slouch_after: float  # seconds of continuous bad posture before the first comment
    slouch_repeat: float  # re-comment at most this often while the slouch continues
    min_gap: float  # minimum seconds between any two (non-important) notifications
    praise_cooldown: float  # minimum seconds between praise messages


PROFILES = {
    "quiet": Profile(slouch_after=60, slouch_repeat=600, min_gap=300, praise_cooldown=3600),
    "normal": Profile(slouch_after=30, slouch_repeat=300, min_gap=180, praise_cooldown=1200),
    "strict": Profile(slouch_after=15, slouch_repeat=120, min_gap=60, praise_cooldown=900),
}
DEFAULT_PROFILE = "normal"

SNOOZE_CHOICES = (
    (15 * 60, "Snooze 15 minutes"),
    (30 * 60, "Snooze 30 minutes"),
    (60 * 60, "Snooze 1 hour"),
)


def next_morning(now, hour=SNOOZE_MORNING_HOUR):
    """Epoch seconds of the next `hour`:00 local time strictly after `now`."""
    current = datetime.fromtimestamp(now)
    target = current.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= current:
        target += timedelta(days=1)
    return target.timestamp()


class NotificationGate:
    def __init__(self, profile=DEFAULT_PROFILE, clock=time.time):
        self._clock = clock
        self.profile_name = profile if profile in PROFILES else DEFAULT_PROFILE
        self._last_sent = None
        self._snoozed_until = None

    @property
    def profile(self):
        return PROFILES[self.profile_name]

    def set_profile(self, name):
        if name not in PROFILES:
            raise ValueError(f"unknown profile: {name}")
        self.profile_name = name

    def snooze(self, seconds=None, until=None):
        self._snoozed_until = until if until is not None else self._clock() + seconds

    def snooze_until_tomorrow(self):
        self.snooze(until=next_morning(self._clock()))

    def resume(self):
        self._snoozed_until = None

    @property
    def snoozed_until(self):
        """Epoch seconds when the snooze ends, or None when not snoozed."""
        if self._snoozed_until is not None and self._clock() >= self._snoozed_until:
            self._snoozed_until = None
        return self._snoozed_until

    def allow(self, kind="info"):
        """True if a notification of this kind may be shown now. Records it as shown."""
        if self.snoozed_until is not None:
            return False
        now = self._clock()
        if (
            kind not in IMPORTANT_KINDS
            and self._last_sent is not None
            and now - self._last_sent < self.profile.min_gap
        ):
            return False
        self._last_sent = now
        return True
