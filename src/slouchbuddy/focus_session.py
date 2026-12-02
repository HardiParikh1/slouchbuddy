"""Focus sessions: a work stretch, then a break you actually have to walk away for.

Focus (default 45 min) -> break (default 10 min). During the break the clock only runs while the
camera sees an empty chair, so sitting there scrolling your phone doesn't count.

Pure logic with an injectable clock (no GUI, no camera), so it is unit-tested without either.
"""
import math
import time

IDLE, FOCUS, BREAK = "idle", "focus", "break"

DEFAULT_FOCUS_MINUTES = 45
DEFAULT_BREAK_MINUTES = 10
EXTEND_SECONDS = 5 * 60

# Lengths offered in the menu (any whole number of minutes from 1 to 240 also works via "Custom").
FOCUS_PRESETS = (25, 30, 45, 60, 90)
BREAK_PRESETS = (5, 10, 15, 20)
MIN_MINUTES, MAX_MINUTES = 1, 240

# How the timer is shown: counting down to zero, or counting up to the limit.
DOWN, UP = "down", "up"
STYLES = (DOWN, UP)

# The chair must look empty this long before it counts as "you left" (the pose detector
# can miss you for a moment while you're still sitting there).
AWAY_GRACE_SECONDS = 10
GET_UP_GRACE_SECONDS = 90  # time to stand up before the first "still here?" nudge
NUDGE_REPEAT_SECONDS = 180
# Give up on a break that never completed after this many times its length (you walked off for
# lunch, or never left): the session ends instead of hanging around forever.
EXPIRE_FACTOR = 3
# A gap between ticks longer than this (sleep, a stalled app) is not counted as time away.
MAX_TICK_GAP_SECONDS = 30

# Events returned by tick() / skip_break().
BREAK_START, STILL_HERE, BREAK_END, BREAK_EXPIRED, FOCUS_START = (
    "break_start", "still_here", "break_end", "break_expired", "focus_start",
)
CHIME_EVENTS = {BREAK_START, BREAK_END}  # the ones worth a sound: you may not be looking


def clock_text(seconds, up=False):
    """63 -> "1:03". Counting down rounds up (0:01 left, not 0:00); counting up rounds down."""
    seconds = max(0, int(seconds) if up else int(math.ceil(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def valid_minutes(value):
    return (isinstance(value, int) and not isinstance(value, bool)
            and MIN_MINUTES <= value <= MAX_MINUTES)


def _minutes(value, default):
    return value if valid_minutes(value) else default


class FocusSession:
    def __init__(self, focus_minutes=DEFAULT_FOCUS_MINUTES, break_minutes=DEFAULT_BREAK_MINUTES,
                 auto_start=False, clock=time.time):
        self._clock = clock
        self.focus_seconds = _minutes(focus_minutes, DEFAULT_FOCUS_MINUTES) * 60
        self.break_seconds = _minutes(break_minutes, DEFAULT_BREAK_MINUTES) * 60
        self.auto_start = auto_start
        self.state = IDLE
        self.away_now = False  # during a break: the chair has been empty long enough to count
        self._reset()

    def set_lengths(self, focus_minutes=None, break_minutes=None):
        """Change the lengths. A session already running keeps the lengths it started with."""
        if focus_minutes is not None:
            self.focus_seconds = _minutes(focus_minutes, self.focus_seconds // 60) * 60
        if break_minutes is not None:
            self.break_seconds = _minutes(break_minutes, self.break_seconds // 60) * 60

    def _reset(self):
        self._focus_total = None  # this session's focus / break length (set when each begins)
        self._break_total = None
        self._focus_ends = None
        self._break_started = None
        self._away_seconds = 0.0
        self._empty_since = None
        self._last_nudge = None
        self._last_tick = self._clock()
        self.away_now = False

    @property
    def active(self):
        return self.state != IDLE

    # --- user actions ----------------------------------------------------------------
    def start(self):
        self._reset()
        self.state = FOCUS
        self._focus_total = self.focus_seconds
        self._focus_ends = self._clock() + self._focus_total

    def stop(self):
        self._reset()
        self.state = IDLE

    def extend(self, seconds=EXTEND_SECONDS):
        """A few more minutes of focus before the break (only while focusing)."""
        if self.state == FOCUS:
            self._focus_total += seconds
            self._focus_ends += seconds

    def skip_break(self):
        """Give up on the break (it doesn't count as taken). Returns events."""
        if self.state != BREAK:
            return []
        return self._finish_break()

    # --- time ------------------------------------------------------------------------
    def tick(self, sees_nobody):
        """Call about once a second. `sees_nobody`: True when the camera sees an empty chair,
        False when it sees you, None when it can't tell (camera paused, no status...).
        Returns a list of events that just happened."""
        now = self._clock()
        dt = now - self._last_tick
        self._last_tick = now
        if dt > MAX_TICK_GAP_SECONDS:
            dt = 0
        events = []

        if self.state == FOCUS:
            if now >= self._focus_ends:
                self.state = BREAK
                self._break_started = now
                self._break_total = self.break_seconds
                self._away_seconds = 0.0
                self._empty_since = None
                self._last_nudge = None
                events.append(BREAK_START)

        elif self.state == BREAK:
            if sees_nobody is True:
                if self._empty_since is None:
                    self._empty_since = now
            elif sees_nobody is False:
                self._empty_since = None
            self.away_now = (
                sees_nobody is True
                and self._empty_since is not None
                and now - self._empty_since >= AWAY_GRACE_SECONDS
            )
            if self.away_now:
                self._away_seconds += dt

            if self._away_seconds >= self._break_total:
                events.append(BREAK_END)
                events.extend(self._finish_break())
            elif now - self._break_started > self._break_total * EXPIRE_FACTOR:
                events.append(BREAK_EXPIRED)
                events.extend(self._finish_break())
            elif (
                sees_nobody is False
                and now - self._break_started >= GET_UP_GRACE_SECONDS
                and (self._last_nudge is None or now - self._last_nudge >= NUDGE_REPEAT_SECONDS)
            ):
                self._last_nudge = now
                events.append(STILL_HERE)
        return events

    def _finish_break(self):
        if self.auto_start:
            self.start()
            return [FOCUS_START]
        self.stop()
        return []

    # --- display ---------------------------------------------------------------------
    @property
    def focus_remaining(self):
        return max(0.0, self._focus_ends - self._clock()) if self.state == FOCUS else 0.0

    @property
    def focus_elapsed(self):
        return max(0.0, self._focus_total - self.focus_remaining) if self.state == FOCUS else 0.0

    @property
    def focus_total(self):
        """Length of the running focus session (including any extra minutes)."""
        return self._focus_total or self.focus_seconds

    @property
    def break_total(self):
        return self._break_total or self.break_seconds

    @property
    def break_remaining(self):
        return max(0.0, self._break_total - self._away_seconds) if self.state == BREAK else 0.0

    @property
    def break_elapsed(self):
        """Time spent away so far (the part of the break that counts)."""
        return min(self._away_seconds, self._break_total) if self.state == BREAK else 0.0

    def status_text(self, style=DOWN):
        if self.state == FOCUS:
            if style == UP:
                return f"Focus: {clock_text(self.focus_elapsed, up=True)} of {clock_text(self._focus_total)}"
            return f"Focus: {clock_text(self.focus_remaining)} left"
        if self.state == BREAK:
            of = clock_text(self._break_total)
            if self.away_now:
                if style == UP:
                    return f"Break: {clock_text(self.break_elapsed, up=True)} of {of} away. Enjoy!"
                return f"Break: {clock_text(self.break_remaining)} left. Enjoy!"
            if style == UP:
                return f"Break: step away to start the clock ({clock_text(self.break_elapsed, up=True)} of {of})"
            return f"Break: step away to start the clock ({clock_text(self.break_remaining)})"
        return "Focus: no session running"

    def title_suffix(self, style=DOWN):
        """Short text for the menu bar next to the score (whole minutes)."""
        if self.state == FOCUS:
            if style == UP:
                return f" · {int(self.focus_elapsed // 60)}/{math.ceil(self._focus_total / 60)}m"
            return f" · {math.ceil(self.focus_remaining / 60)}m"
        if self.state == BREAK:
            if style == UP:
                return f" ☕ {int(self.break_elapsed // 60)}/{math.ceil(self._break_total / 60)}m"
            return f" ☕ {math.ceil(self.break_remaining / 60)}m"
        return ""

    def message(self, event):
        """Notification text for an event."""
        break_min = (self._break_total or self.break_seconds) // 60
        focus_min = (self._focus_total or self.focus_seconds) // 60
        return {
            BREAK_START: f"Break time! Step away from your laptop for {break_min} minutes. "
                         "Stretch, walk around, look out a window.",
            STILL_HERE: f"Still here? Your break clock starts when you step away "
                        f"({clock_text(self.break_remaining)} to go).",
            BREAK_END: "Break's over. Welcome back!",
            BREAK_EXPIRED: "Break ended. Start another focus session whenever you're ready.",
            FOCUS_START: f"Next focus session started ({focus_min} minutes).",
        }[event]
