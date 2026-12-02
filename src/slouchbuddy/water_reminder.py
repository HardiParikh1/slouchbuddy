"""Water reminders: a timer that only runs while you're at your desk, plus a daily glass count.

Pure logic with an injectable clock (no GUI), so it is unit-tested without a display.
"""
import time

INTERVAL_CHOICES_MIN = (30, 45, 60, 90)
DEFAULT_INTERVAL_MIN = 60

# The camera has to see you (or be waiting for calibration) for time to count: while you're
# away, paused or the laptop sleeps, you can't be reminded and nothing piles up.
PRESENT_STATES = {"good", "bad", "uncalibrated"}

# A gap between ticks longer than this (sleep, a stalled app) isn't counted as time at the desk.
MAX_TICK_GAP_SECONDS = 30

MESSAGES = (
    "Time for a glass of water.",
    "Water break! Your brain will thank you.",
    "Sip sip. A glass of water, please.",
)


class WaterReminder:
    def __init__(self, interval_minutes=DEFAULT_INTERVAL_MIN, clock=time.time):
        self._clock = clock
        self.interval = self._seconds(interval_minutes)
        self._present_seconds = 0.0
        self._last_tick = clock()

    @staticmethod
    def _seconds(minutes):
        return (minutes if minutes in INTERVAL_CHOICES_MIN else DEFAULT_INTERVAL_MIN) * 60

    def set_interval(self, minutes):
        self.interval = self._seconds(minutes)

    def tick(self, present):
        """Call regularly (about once a second) with whether you're at your desk."""
        now = self._clock()
        dt = now - self._last_tick
        self._last_tick = now
        if present and 0 < dt <= MAX_TICK_GAP_SECONDS:
            self._present_seconds += dt

    @property
    def due(self):
        return self._present_seconds >= self.interval

    @property
    def seconds_left(self):
        return max(0, self.interval - self._present_seconds)

    def restart(self):
        """You drank (or the reminder was just shown, or switched on): count from zero again."""
        self._present_seconds = 0.0
        self._last_tick = self._clock()


def glasses_today(saved, today):
    """Glass count for `today` (a "YYYY-MM-DD" string) from the saved settings."""
    log = saved.get("water_today")
    if isinstance(log, dict) and log.get("date") == today and isinstance(log.get("count"), int):
        return log["count"]
    return 0


def log_glass(saved, today):
    """Add one glass to today's count in `saved` (the settings dict). Returns the new count."""
    count = glasses_today(saved, today) + 1
    saved["water_today"] = {"date": today, "count": count}
    return count
