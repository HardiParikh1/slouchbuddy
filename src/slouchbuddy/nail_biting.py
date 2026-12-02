"""Nail-biting detection (beta): are your fingertips at your mouth, and for how long?

The geometry and the timing are plain functions and a small state machine (injectable clock), so
they are unit-tested without a camera. app.py feeds them landmarks from MediaPipe.

This detects *fingers at the mouth*, not biting itself. Eating, drinking, a hand resting on the
chin or a yawn can look the same, which is why it waits a couple of seconds and is only a beta.
"""
import math
import time

# Landmark ids of the five fingertips in MediaPipe Hands (thumb, index, middle, ring, pinky).
FINGERTIPS = (4, 8, 12, 16, 20)

# How close a fingertip must be to the mouth, as a fraction of the head's width (ear to ear),
# so it works at any distance from the camera.
SENSITIVITY = {"low": 0.35, "medium": 0.5, "high": 0.7}
DEFAULT_SENSITIVITY = "medium"

DWELL_SECONDS = 2.0  # fingers must stay at the mouth this long before it counts
GAP_TOLERANCE_SECONDS = 0.7  # a missed detection this short doesn't restart the count

# How strong the habit is decides how often you are reminded while your fingers stay at your mouth
# (and between one episode and the next): a light habit gets a gentle nudge now and then, a strong
# one gets nagged much more often.
HABIT_REPEAT_SECONDS = {"low": 45, "medium": 15, "high": 5}
DEFAULT_HABIT = "medium"
MIN_HEAD_WIDTH = 0.02  # a "head" narrower than this (fraction of the frame) is a detection glitch


def sensitivity_or_default(value):
    return value if value in SENSITIVITY else DEFAULT_SENSITIVITY


def habit_or_default(value):
    return value if value in HABIT_REPEAT_SECONDS else DEFAULT_HABIT


def repeat_seconds_for(habit):
    return HABIT_REPEAT_SECONDS[habit_or_default(habit)]


def face_reference(mouth_left, mouth_right, left_ear, right_ear):
    """(mouth_x, mouth_y, head_width) from four (x, y) points in frame coordinates, or None when
    the head looks too small to trust."""
    head_width = math.hypot(left_ear[0] - right_ear[0], left_ear[1] - right_ear[1])
    if head_width < MIN_HEAD_WIDTH:
        return None
    return ((mouth_left[0] + mouth_right[0]) / 2, (mouth_left[1] + mouth_right[1]) / 2, head_width)


def fingers_at_mouth(fingertips, reference, sensitivity=DEFAULT_SENSITIVITY):
    """True if any fingertip (list of (x, y)) is within reach of the mouth."""
    if reference is None or not fingertips:
        return False
    mouth_x, mouth_y, head_width = reference
    radius = SENSITIVITY[sensitivity_or_default(sensitivity)] * head_width
    return any(math.hypot(x - mouth_x, y - mouth_y) <= radius for x, y in fingertips)


class NailBitingTracker:
    """Decides when "fingers at the mouth" has lasted long enough to nudge, and how often to repeat.

    The first alert comes after `dwell_seconds`. After that you are reminded every
    `repeat_seconds` for as long as the fingers stay at your mouth, and a hand that goes down and
    comes straight back up is not let off sooner than that either.
    """

    def __init__(self, dwell_seconds=DWELL_SECONDS, gap_seconds=GAP_TOLERANCE_SECONDS,
                 repeat_seconds=HABIT_REPEAT_SECONDS[DEFAULT_HABIT], clock=time.time):
        self.dwell_seconds = dwell_seconds
        self.gap_seconds = gap_seconds
        self.repeat_seconds = repeat_seconds  # may be changed at any time (the habit setting)
        self._clock = clock
        self._near_since = None
        self._last_near = None
        self._last_alert = None

    def update(self, near):
        """Feed one detection result (True: fingers at the mouth, False: not). Returns True when
        an alert should fire now."""
        now = self._clock()
        if not near:
            if self._last_near is not None and now - self._last_near > self.gap_seconds:
                self._near_since = None  # the hand really left: the dwell starts over
            return False

        if self._near_since is None or (self._last_near is not None and now - self._last_near > self.gap_seconds):
            self._near_since = now
        self._last_near = now

        if now - self._near_since < self.dwell_seconds:
            return False
        if self._last_alert is not None and now - self._last_alert < self.repeat_seconds:
            return False
        self._last_alert = now
        return True

    def reset(self):
        self._near_since = None
        self._last_near = None
