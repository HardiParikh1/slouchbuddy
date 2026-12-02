"""The brain behind a front end: turns the monitor's status into notifications, focus sessions,
music, water reminders and nail-biting alerts, and handles every menu choice.

It has no GUI and no platform code. A front end (the koala card on Windows/Linux) gives it an
`Effects` object to show messages and send commands, calls `update(status)` a couple of times a
second and draws the returned `Frame`. Everything with timing takes an injectable clock, so it is
unit-tested without a display, a camera or speakers.
"""
import time
from dataclasses import dataclass

from slouchbuddy import music, settings
from slouchbuddy.buddy_brain import BuddyBrain
from slouchbuddy.focus_session import (
    BREAK, CHIME_EVENTS, DOWN, FOCUS, MAX_MINUTES, MIN_MINUTES, STYLES, FocusSession, clock_text, valid_minutes,
)
from slouchbuddy.notify_gate import NotificationGate
from slouchbuddy.wake_reminder import REMINDER_MESSAGE, WakeDetector
from slouchbuddy.water_reminder import MESSAGES as WATER_MESSAGES
from slouchbuddy.water_reminder import PRESENT_STATES, WaterReminder, glasses_today, log_glass

NAIL_MESSAGES = (
    "Fingers at your mouth! Hands down.",
    "Nail check: try a fidget toy or some gum instead.",
    "Psst, no nibbling. Give your hands a stretch.",
)
NAIL_INTRO = ("Nail-biting watch is on (beta). I'll nudge you when your fingers stay at your mouth for a "
              "couple of seconds, and again if they don't come down. I can't tell biting from eating or "
              "resting your chin.")
NAIL_HABIT_LABELS = (
    ("low", "Low habit: remind every 45 seconds"),
    ("medium", "Medium habit: every 15 seconds"),
    ("high", "High habit: every 5 seconds"),
)
CALIBRATE_FIRST = ("Calibrate first (sit upright, then choose Calibrate) so I can tell when you step away.")


class Effects:
    """What the coordinator needs from a front end. Override the methods you support."""

    def deliver(self, text, kind, chime):
        """Show a message the gate approved (and play the chime if `chime`)."""

    def tell(self, text):
        """Show a direct answer to something the user just clicked (never rate-limited)."""

    def send_command(self, name):
        """Send a command to the camera process ("break", "reload_settings"...)."""

    def ask_minutes(self, prompt, default):
        """Ask for a whole number of minutes. Returns (ok, value): ok False = cancelled."""
        return False, None

    def choose_folder(self):
        """Ask for a folder. Returns its path, or "" if cancelled."""
        return ""


@dataclass
class Frame:
    """What the front end should draw right now."""
    mood: str
    snoozed: bool = False
    timer_text: str = ""  # e.g. "Focus 32:10"; "" when there is nothing to show


def snooze_label(until):
    if until is None:
        return "Notifications: on"
    return "Snoozed until " + time.strftime("%H:%M", time.localtime(until))


def water_label(enabled, glasses, seconds_left):
    count = f"{glasses} glass" + ("" if glasses == 1 else "es") + " today"
    if not enabled:
        return f"{count} · reminders off"
    return f"{count} · next in {max(1, round(seconds_left / 60))} min"


def nails_label(enabled):
    return "Watching for fingers at your mouth" if enabled else "Off: the camera isn't looking for this"


class Coordinator:
    def __init__(self, effects, music_player, saved=None, clock=time.time, save=settings.save):
        self.effects = effects
        self.music = music_player
        self.settings = settings.load() if saved is None else saved
        self._save = save
        self._clock = clock
        self.gate = NotificationGate(self.settings["notification_profile"], clock=clock)
        self.brain = BuddyBrain(clock=clock, profile=self.gate.profile)
        self.focus = FocusSession(
            self.settings["focus_minutes"], self.settings["break_minutes"],
            auto_start=bool(self.settings["focus_auto_start"]), clock=clock,
        )
        self.water = WaterReminder(self.settings["water_interval_minutes"], clock=clock)
        self.wake = WakeDetector(clock=clock)
        self.music.set_volume(music.volume_or(self.settings["music_volume"]))
        self.music.set_folder(self.settings["music_folder"])
        self.music_preview = False  # "Play music now": music outside a focus session
        self.status = None  # the latest status from the monitor
        self._nail_seen = None  # last nail-alert count seen

    def _persist(self):
        self._save(self.settings)

    # --- the once-or-twice-a-second update --------------------------------------------------
    def update(self, status):
        self.status = status
        self._update_focus(status)
        self._update_nails(status)
        self.music.set_target(self._wanted_music())

        view = self.brain.update(status)
        # During a break the posture coach stays quiet; a running focus session also replaces the
        # plain "time for a break" reminder.
        hush = self.focus.state == BREAK or (view.kind == "break" and self.focus.active)
        if view.message and not hush and self.gate.allow(view.kind or "info"):
            self.effects.deliver(view.message, view.kind or "info", bool(view.alert))

        self._update_water(status)
        return Frame(view.mood, snoozed=self.gate.snoozed_until is not None, timer_text=self.timer_text())

    def tick_music(self):
        """Call about 10 times a second: moves the music fades along."""
        self.music.tick()

    def check_wake(self):
        """Call every few seconds: a friendly reminder when the laptop wakes from sleep."""
        if self.wake.check() and self.gate.allow("info"):
            self.effects.deliver(REMINDER_MESSAGE, "info", False)

    def shutdown(self):
        self.music.shutdown()

    # --- focus sessions ------------------------------------------------------------------
    @property
    def timer_style(self):
        style = self.settings.get("timer_style")
        return style if style in STYLES else DOWN

    def _update_focus(self, status):
        state = status.get("state") if status else None
        # True = the camera sees an empty chair, False = it sees you, None = it can't tell.
        sees_nobody = True if state == "no_pose" else False if state in ("good", "bad") else None
        for event in self.focus.tick(sees_nobody):
            self._on_focus_event(event)

    def _on_focus_event(self, event):
        if self.gate.allow("break"):  # break-kind alerts skip the spacing rule but obey snooze
            self.effects.deliver(self.focus.message(event), "break", event in CHIME_EVENTS)
        if event == "break_end":
            self.effects.send_command("break")  # a real break: reset the plain break-reminder timer too

    def focus_status(self):
        return self.focus.status_text(self.timer_style)

    def timer_text(self):
        """Short timer text for the card (empty if hidden or no session)."""
        if not self.settings["timer_in_menubar"] or not self.focus.active:
            return ""
        f = self.focus
        up = self.timer_style != DOWN
        if f.state == FOCUS:
            if up:
                return f"Focus {clock_text(f.focus_elapsed, up=True)} / {clock_text(f.focus_total)}"
            return f"Focus {clock_text(f.focus_remaining)}"
        if not f.away_now:
            return "Break: step away"
        if up:
            return f"Break {clock_text(f.break_elapsed, up=True)} / {clock_text(f.break_total)}"
        return f"Break {clock_text(f.break_remaining)}"

    def start_focus(self):
        if not (self.status and self.status.get("calibrated")):
            # Without calibration the camera can't tell an empty chair from a person.
            self.effects.tell(CALIBRATE_FIRST)
            return
        self.focus.start()
        self.effects.send_command("break")

    def stop_focus(self):
        self.focus.stop()

    def extend_focus(self):
        self.focus.extend()

    def skip_break(self):
        for event in self.focus.skip_break():
            self._on_focus_event(event)

    def toggle_focus_auto(self):
        self.focus.auto_start = not self.focus.auto_start
        self.settings["focus_auto_start"] = self.focus.auto_start
        self._persist()

    def set_length(self, slot, minutes):
        """slot is "focus_minutes" or "break_minutes". A running session keeps its own length."""
        self.settings[slot] = minutes
        self.focus.set_lengths(**{slot: minutes})
        self._persist()

    def custom_length(self, slot):
        what = "focus session" if slot == "focus_minutes" else "break"
        ok, minutes = self.effects.ask_minutes(f"How many minutes should a {what} last?", self.settings[slot])
        if not ok:
            return
        if not valid_minutes(minutes):
            self.effects.tell(f"Please enter a whole number of minutes from {MIN_MINUTES} to {MAX_MINUTES}.")
            return
        self.set_length(slot, minutes)

    def set_timer_style(self, style):
        self.settings["timer_style"] = style
        self._persist()

    def toggle_timer_display(self):
        self.settings["timer_in_menubar"] = not self.settings["timer_in_menubar"]
        self._persist()

    # --- music --------------------------------------------------------------------------
    def _wanted_music(self):
        if self.focus.active:
            self.music_preview = False  # a session takes over
            return music.wanted_choice(self.focus.state, self.settings)
        return music.preview_choice(self.settings) if self.music_preview else None

    def toggle_music_preview(self):
        """Play (or stop) your focus music right now, e.g. to try a sound or the volume."""
        if not self.focus.active:
            self.music_preview = not self.music_preview

    def toggle_music(self):
        self.settings["music_enabled"] = not self.settings["music_enabled"]
        self._persist()

    def set_music_choice(self, slot, key):
        """slot is "music_focus" or "music_break"."""
        if key == "folder" and not self.settings["music_folder"] and not self.choose_music_folder():
            return  # asked for a folder and none was chosen: leave the choice as it was
        self.settings[slot] = key
        self._persist()

    def set_music_volume(self, level):
        self.settings["music_volume"] = level
        self.music.set_volume(level)
        self._persist()

    def choose_music_folder(self):
        folder = self.effects.choose_folder()
        if not folder:
            return False
        count = len(music.list_tracks(folder, self.music._extensions))
        if not count:
            self.effects.tell("I couldn't find any songs I can play in that folder.")
            return False
        self.settings["music_folder"] = folder
        self.music.set_folder(folder)
        self._persist()
        self.effects.tell(f"Found {count} song{'s' if count != 1 else ''} in your music folder.")
        return True

    # --- water --------------------------------------------------------------------------
    def glasses_today(self):
        return glasses_today(self.settings, time.strftime("%Y-%m-%d", time.localtime(self._clock())))

    def water_status(self):
        return water_label(self.settings["water_enabled"], self.glasses_today(), self.water.seconds_left)

    def _update_water(self, status):
        self.water.tick(bool(status) and status.get("state") in PRESENT_STATES)
        # Only count a reminder as shown if the gate let it through; otherwise try again next time.
        if (self.settings["water_enabled"] and self.water.due and self.focus.state != BREAK
                and self.gate.allow("water")):
            self.effects.deliver(WATER_MESSAGES[self.glasses_today() % len(WATER_MESSAGES)], "water", False)
            self.water.restart()

    def drank_water(self):
        log_glass(self.settings, time.strftime("%Y-%m-%d", time.localtime(self._clock())))
        self.water.restart()
        self._persist()

    def toggle_water(self):
        self.settings["water_enabled"] = not self.settings["water_enabled"]
        self.water.restart()  # no stale countdown when it is switched back on
        self._persist()

    def set_water_interval(self, minutes):
        self.settings["water_interval_minutes"] = minutes
        self.water.set_interval(minutes)
        self._persist()

    # --- nail biting ---------------------------------------------------------------------
    def nails_status(self):
        return nails_label(self.settings["nails_enabled"])

    def _update_nails(self, status):
        """Turn the monitor's nail-alert counter into a message when it goes up."""
        count = status.get("nail_alerts") if status else None
        if not isinstance(count, int):
            return
        if self._nail_seen is None or count < self._nail_seen:  # first status, or the monitor restarted
            self._nail_seen = count
            return
        if count == self._nail_seen:
            return
        self._nail_seen = count
        if not self.settings["nails_enabled"] or self.focus.state == BREAK:
            return
        if self.gate.allow("nails"):
            self.effects.deliver(NAIL_MESSAGES[count % len(NAIL_MESSAGES)], "nails", True)

    def toggle_nails(self):
        enabled = not self.settings["nails_enabled"]
        self.settings["nails_enabled"] = enabled
        if enabled and not self.settings["nails_intro_seen"]:
            self.settings["nails_intro_seen"] = True
            self.effects.tell(NAIL_INTRO)
        self._persist()
        self.effects.send_command("reload_settings")  # the camera process starts or stops looking for hands

    def set_nails_habit(self, level):
        self.settings["nails_habit"] = level
        self._persist()
        self.effects.send_command("reload_settings")

    # --- notifications -------------------------------------------------------------------
    def set_profile(self, name):
        self.gate.set_profile(name)
        self.brain.profile = self.gate.profile
        self.settings["notification_profile"] = name
        self._persist()

    def snooze(self, seconds):
        """Silence notifications and chimes (monitoring continues). None = until tomorrow morning."""
        if seconds is None:
            self.gate.snooze_until_tomorrow()
        else:
            self.gate.snooze(seconds)

    def resume_notifications(self):
        self.gate.resume()

    def snooze_status(self):
        return snooze_label(self.gate.snoozed_until)
