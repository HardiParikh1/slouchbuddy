"""macOS menu bar app: an animated koala in the menu bar that reacts to your posture.

The koala lives only in the menu bar (no window on screen); anything it has to say arrives
as a notification. Click it to calibrate, pause, open the camera view or the dashboard.

    slouchbuddy menubar
"""
import os
import subprocess
import time
import webbrowser

import rumps

from slouchbuddy import buddy_brain, config, dialogs, ipc, koala, launcher, music, nail_biting, settings
from slouchbuddy.buddy_brain import BuddyBrain
from slouchbuddy.focus_session import (
    BREAK, BREAK_PRESETS, CHIME_EVENTS, DOWN, FOCUS_PRESETS, MAX_MINUTES, MIN_MINUTES, STYLES, UP, FocusSession,
    valid_minutes,
)
from slouchbuddy.notify_gate import PROFILES, SNOOZE_CHOICES, NotificationGate
from slouchbuddy.notifications import play_alert_sound, send_notification
from slouchbuddy.water_reminder import (
    INTERVAL_CHOICES_MIN, MESSAGES as WATER_MESSAGES, PRESENT_STATES, WaterReminder, glasses_today, log_glass,
)
from slouchbuddy.wake_reminder import REMINDER_MESSAGE, TICK_SECONDS, WakeDetector

NOTIFICATION_TITLE = "Slouchbuddy 🐨"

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

STATE_TEXT = {
    "good": "Good posture",
    "bad": "Bad posture",
    "no_pose": "Can't see you",
    "uncalibrated": "Not calibrated: sit upright, then Calibrate",
    "paused": "Paused (camera off)",
    "camera_error": "Camera unavailable (check permissions)",
}


def title_for(status):
    """Text shown next to the koala in the menu bar: the live score, when there is one."""
    if status and status.get("state") in ("good", "bad") and status.get("score") is not None:
        return f' {status["score"]}'
    return ""


def snooze_label(until):
    """Status line at the top of the Notifications submenu."""
    if until is None:
        return "Notifications: on"
    return "Snoozed until " + time.strftime("%-I:%M %p", time.localtime(until))


def water_label(enabled, glasses, seconds_left):
    """Greyed-out status line at the top of the Water submenu."""
    count = f"{glasses} glass" + ("" if glasses == 1 else "es") + " today"
    if not enabled:
        return f"💧 {count} · reminders off"
    return f"💧 {count} · next in {max(1, round(seconds_left / 60))} min"


def nails_label(enabled):
    return "Watching for fingers at your mouth" if enabled else "Off: the camera isn't looking for this"


class PostureMenuBar(rumps.App):
    def __init__(self):
        icon_dir = os.path.join(config.DATA_ROOT, "data", "icons")
        self.icon_dir = icon_dir
        self.frames = {mood: koala.icon_frame_paths(mood, icon_dir) for mood in koala.MOODS}
        self.zzz_frames = {}  # snoozed variants (Zzz drawn over the koala), rendered on first use
        super().__init__(
            "Slouchbuddy", title="", icon=self.frames[buddy_brain.SLEEPING][0], quit_button=None
        )
        self.settings = settings.load()
        self.gate = NotificationGate(self.settings["notification_profile"])
        self.brain = BuddyBrain(profile=self.gate.profile)
        self.mood = buddy_brain.SLEEPING
        self.comment = None
        self.comment_until = 0
        self.status_item = rumps.MenuItem("Starting…")
        self.view_item = rumps.MenuItem("Show live view", callback=self.toggle_view)
        self.pause_item = rumps.MenuItem("Pause monitoring", callback=self.toggle_pause)
        self.profile_items = {}
        self.notif_status_item = rumps.MenuItem(snooze_label(None))  # no callback: greyed-out label
        self.resume_item = rumps.MenuItem("Resume now")  # only clickable while snoozed
        notifications_menu = rumps.MenuItem("Notifications")
        notifications_menu.add(self.notif_status_item)
        notifications_menu.add(rumps.separator)
        for name in PROFILES:
            item = rumps.MenuItem(name.capitalize(), callback=lambda _, n=name: self.set_profile(n))
            item.state = int(name == self.gate.profile_name)
            self.profile_items[name] = item
            notifications_menu.add(item)
        notifications_menu.add(rumps.separator)
        for seconds, label in SNOOZE_CHOICES:
            notifications_menu.add(rumps.MenuItem(label, callback=lambda _, s=seconds: self.snooze(s)))
        notifications_menu.add(rumps.MenuItem("Snooze until tomorrow", callback=lambda _: self.snooze(None)))
        notifications_menu.add(rumps.separator)
        notifications_menu.add(self.resume_item)

        self.water = WaterReminder(self.settings["water_interval_minutes"])
        self.water_status_item = rumps.MenuItem(  # no callback: greyed-out label
            water_label(self.settings["water_enabled"], glasses_today(self.settings, time.strftime("%Y-%m-%d")),
                        self.water.seconds_left))
        self.water_toggle_item = rumps.MenuItem("Remind me to drink water", callback=self.toggle_water)
        self.water_toggle_item.state = int(self.settings["water_enabled"])
        self.water_interval_items = {}
        water_menu = rumps.MenuItem("Water")
        water_menu.add(self.water_status_item)
        water_menu.add(rumps.MenuItem("I drank water", callback=self.drank_water))
        water_menu.add(rumps.separator)
        water_menu.add(self.water_toggle_item)
        for minutes in INTERVAL_CHOICES_MIN:
            item = rumps.MenuItem(f"Every {minutes} minutes", callback=lambda _, m=minutes: self.set_water_interval(m))
            item.state = int(minutes == self.water.interval // 60)
            self.water_interval_items[minutes] = item
            water_menu.add(item)
        self.focus = FocusSession(
            self.settings["focus_minutes"], self.settings["break_minutes"],
            auto_start=bool(self.settings["focus_auto_start"]),
        )
        self.focus_status_item = rumps.MenuItem(self.focus.status_text())  # no callback: greyed-out label
        self.focus_start_item = rumps.MenuItem("Start focus session", callback=self.start_focus)
        self.focus_stop_item = rumps.MenuItem("Stop session")
        self.focus_extend_item = rumps.MenuItem("+5 minutes of focus")
        self.focus_skip_item = rumps.MenuItem("Skip break")
        self.focus_auto_item = rumps.MenuItem("Auto-start next session after a break", callback=self.toggle_focus_auto)
        self.focus_auto_item.state = int(self.focus.auto_start)
        focus_menu = rumps.MenuItem("Focus session")
        for item in (self.focus_status_item, rumps.separator, self.focus_start_item, self.focus_extend_item,
                     self.focus_skip_item, self.focus_stop_item, rumps.separator):
            focus_menu.add(item)

        # Session lengths: presets plus a "Custom…" entry that asks for any number of minutes.
        self.length_items = {}
        for slot, title, presets in (("focus_minutes", "Focus length", FOCUS_PRESETS),
                                     ("break_minutes", "Break length", BREAK_PRESETS)):
            submenu = rumps.MenuItem(title)
            self.length_items[slot] = {}
            for minutes in presets:
                item = rumps.MenuItem(f"{minutes} minutes", callback=lambda _, sl=slot, m=minutes: self.set_length(sl, m))
                self.length_items[slot][minutes] = item
                submenu.add(item)
            custom = rumps.MenuItem("Custom…", callback=lambda _, sl=slot: self.custom_length(sl))
            self.length_items[slot]["custom"] = custom
            submenu.add(custom)
            focus_menu.add(submenu)
            self.refresh_length_checks(slot)

        # How the timer is shown: counting down or up, and whether it goes in the menu bar.
        timer_menu = rumps.MenuItem("Timer display")
        self.timer_style_items = {}
        for style, label in ((DOWN, "Count down (time left)"), (UP, "Count up (time so far)")):
            item = rumps.MenuItem(label, callback=lambda _, st=style: self.set_timer_style(st))
            item.state = int(style == self.timer_style)
            self.timer_style_items[style] = item
            timer_menu.add(item)
        timer_menu.add(rumps.separator)
        self.timer_menubar_item = rumps.MenuItem("Show timer in menu bar", callback=self.toggle_timer_menubar)
        self.timer_menubar_item.state = int(bool(self.settings["timer_in_menubar"]))
        timer_menu.add(self.timer_menubar_item)
        focus_menu.add(timer_menu)
        focus_menu.add(rumps.separator)
        focus_menu.add(self.focus_auto_item)
        self.music = music.MusicController(
            music.NSSoundBackend(), os.path.join(config.DATA_ROOT, "data", "music"),
            volume=music.volume_or(self.settings["music_volume"]), folder=self.settings["music_folder"],
        )
        self.music_status_item = rumps.MenuItem(self.music.status_text())  # no callback: greyed-out label
        self.music_toggle_item = rumps.MenuItem("Play music during sessions", callback=self.toggle_music)
        self.music_toggle_item.state = int(self.settings["music_enabled"])
        music_menu = rumps.MenuItem("Music")
        self.music_preview = False  # "Play music now": music outside a focus session
        self.music_play_item = rumps.MenuItem("Play music now", callback=self.toggle_music_preview)
        music_menu.add(self.music_status_item)
        music_menu.add(self.music_play_item)
        music_menu.add(self.music_toggle_item)
        music_menu.add(rumps.separator)
        self.music_choice_items = {}
        for slot, title, default in (("music_focus", "Focus music", music.DEFAULT_FOCUS),
                                     ("music_break", "Break music", music.DEFAULT_BREAK)):
            submenu = rumps.MenuItem(title)
            current = music.choice_or(self.settings[slot], default)
            self.music_choice_items[slot] = {}
            for key, label in music.CHOICES:
                item = rumps.MenuItem(label, callback=lambda _, sl=slot, k=key: self.set_music_choice(sl, k))
                item.state = int(key == current)
                self.music_choice_items[slot][key] = item
                submenu.add(item)
            music_menu.add(submenu)
        volume_menu = rumps.MenuItem("Volume")
        self.music_volume_items = {}
        for level in music.VOLUME_CHOICES:
            item = rumps.MenuItem(f"{round(level * 100)}%", callback=lambda _, v=level: self.set_music_volume(v))
            item.state = int(level == self.music.volume)
            self.music_volume_items[level] = item
            volume_menu.add(item)
        music_menu.add(volume_menu)
        music_menu.add(rumps.MenuItem("Choose my music folder…", callback=self.choose_music_folder))
        self._nail_seen = None  # last nail-alert count seen from the monitor
        self.nails_status_item = rumps.MenuItem(nails_label(self.settings["nails_enabled"]))  # greyed-out label
        self.nails_toggle_item = rumps.MenuItem("Watch for nail biting", callback=self.toggle_nails)
        self.nails_toggle_item.state = int(bool(self.settings["nails_enabled"]))
        nails_menu = rumps.MenuItem("Nail biting (beta)")
        nails_menu.add(self.nails_status_item)
        nails_menu.add(self.nails_toggle_item)
        nails_menu.add(rumps.separator)
        nails_menu.add(rumps.MenuItem("If my hand stays at my mouth, remind me:"))  # greyed-out heading
        self.nails_habit_items = {}
        current = nail_biting.habit_or_default(self.settings["nails_habit"])
        for level, label in NAIL_HABIT_LABELS:
            item = rumps.MenuItem(label, callback=lambda _, lv=level: self.set_nails_habit(lv))
            item.state = int(level == current)
            self.nails_habit_items[level] = item
            nails_menu.add(item)
        self.menu = [
            self.status_item,
            None,
            self.view_item,
            rumps.MenuItem("Calibrate (sit upright first)", callback=lambda _: ipc.send_command("calibrate")),
            rumps.MenuItem("I took a break", callback=lambda _: ipc.send_command("break")),
            self.pause_item,
            focus_menu,
            music_menu,
            nails_menu,
            water_menu,
            notifications_menu,
            None,
            rumps.MenuItem("Open dashboard", callback=self.open_dashboard),
            rumps.MenuItem("Quit Slouchbuddy", callback=self.quit),
        ]

        self.monitor = None
        self.dashboard = None
        self.wake = WakeDetector()
        self.start_monitor()

        self.refresh_timer = rumps.Timer(self.refresh, 1)
        self.refresh_timer.start()
        self.animation_timer = rumps.Timer(self.animate, koala.FRAME_SECONDS)
        self.animation_timer.start()
        self.wake_timer = rumps.Timer(self.check_wake, TICK_SECONDS)
        self.wake_timer.start()
        self.music_timer = rumps.Timer(lambda _: self.music.tick(), 0.1)  # fades need a faster beat
        self.music_timer.start()

    def start_monitor(self):
        self.monitor = launcher.spawn_monitor()

    def refresh(self, _):
        if self.monitor is not None and self.monitor.poll() is not None:
            self.start_monitor()  # monitor crashed: restart it

        status = ipc.read_status()
        snoozed_until = self.gate.snoozed_until
        self.update_focus(status)
        self.update_nails(status)
        if self.focus.active:
            self.music_preview = False  # a session takes over
            wanted = music.wanted_choice(self.focus.state, self.settings)
        else:
            wanted = music.preview_choice(self.settings) if self.music_preview else None
        self.music.set_target(wanted)
        self.music_play_item.title = "Stop music" if self.music_preview else "Play music now"
        self.music_status_item.title = self.music.status_text()
        self.title = title_for(status)
        if self.settings["timer_in_menubar"]:
            self.title += self.focus.title_suffix(self.timer_style)
        self.notif_status_item.title = snooze_label(snoozed_until)
        self.resume_item.set_callback(self.resume_notifications if snoozed_until else None)

        view = self.brain.update(status)
        self.mood = view.mood
        # During a break the posture coach stays quiet; a running focus session also replaces
        # the plain "time for a break" reminder.
        hush = self.focus.state == BREAK or (view.kind == "break" and self.focus.active)
        if view.message and not hush:
            self.comment, self.comment_until = view.message, time.time() + 45
            if self.gate.allow(view.kind or "info"):
                send_notification(NOTIFICATION_TITLE, view.message)
                if view.alert:
                    play_alert_sound()  # right after the notification, so they land together

        self.update_water(status)

        if status is None:
            self.status_item.title = "Starting…"
            return

        text = STATE_TEXT.get(status["state"], status["state"])
        if status["state"] == "bad" and status.get("reasons"):
            text = f'Bad posture: {status["reasons"]}'
        elif status["state"] == "good":
            text = f'Good posture ({status["score"]}/100)'
        if status.get("break_overdue") and not self.focus.active:
            text += " · take a break!"
        if self.focus.active:
            text += " · " + self.focus.status_text(self.timer_style)  # visible even if the menu bar timer is off
        if self.comment and time.time() < self.comment_until:
            text = f"🐨 {self.comment}"
        self.status_item.title = text

        self.view_item.title = "Hide live view" if status.get("window_visible") else "Show live view"
        self.pause_item.title = "Resume monitoring" if status["state"] == "paused" else "Pause monitoring"

    def animate(self, _):
        if self.gate.snoozed_until:
            if self.mood not in self.zzz_frames:
                self.zzz_frames[self.mood] = koala.icon_frame_paths(self.mood, self.icon_dir, snoozed=True)
            frames = self.zzz_frames[self.mood]
        else:
            frames = self.frames[self.mood]
        self.icon = frames[int(time.time() / koala.FRAME_SECONDS) % len(frames)]

    def check_wake(self, _):
        if self.wake.check() and self.gate.allow("info"):
            send_notification(NOTIFICATION_TITLE, REMINDER_MESSAGE)

    def update_focus(self, status):
        state = status.get("state") if status else None
        # True = the camera sees an empty chair, False = it sees you, None = it can't tell.
        sees_nobody = True if state == "no_pose" else False if state in ("good", "bad") else None
        for event in self.focus.tick(sees_nobody):
            self.on_focus_event(event)
        self.update_focus_menu()

    def on_focus_event(self, event):
        if self.gate.allow("break"):  # break-kind alerts skip the spacing rule but obey snooze
            send_notification(NOTIFICATION_TITLE, self.focus.message(event))
            if event in CHIME_EVENTS:
                play_alert_sound()
        if event == "break_end":
            ipc.send_command("break")  # a real break: reset the plain break-reminder timer too

    def update_focus_menu(self):
        self.focus_status_item.title = self.focus.status_text(self.timer_style)
        idle, focusing, on_break = (not self.focus.active, self.focus.state == "focus", self.focus.state == BREAK)
        self.focus_start_item.set_callback(self.start_focus if idle else None)
        self.focus_extend_item.set_callback(self.extend_focus if focusing else None)
        self.focus_skip_item.set_callback(self.skip_break if on_break else None)
        self.focus_stop_item.set_callback(self.stop_focus if self.focus.active else None)

    def start_focus(self, _):
        status = ipc.read_status()
        if not (status and status.get("calibrated")):
            # Without calibration the camera can't tell an empty chair from a person.
            send_notification(NOTIFICATION_TITLE, "Calibrate first (sit upright, then choose Calibrate) "
                              "so I can tell when you step away.")
            return
        self.focus.start()
        ipc.send_command("break")
        self.update_focus_menu()

    def stop_focus(self, _):
        self.focus.stop()
        self.update_focus_menu()

    def extend_focus(self, _):
        self.focus.extend()
        self.update_focus_menu()

    def skip_break(self, _):
        for event in self.focus.skip_break():
            self.on_focus_event(event)
        self.update_focus_menu()

    def update_nails(self, status):
        """Turn the monitor's nail-alert counter into a notification when it goes up."""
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
            send_notification(NOTIFICATION_TITLE, NAIL_MESSAGES[count % len(NAIL_MESSAGES)])
            play_alert_sound()

    def toggle_nails(self, _):
        enabled = not self.settings["nails_enabled"]
        self.settings["nails_enabled"] = enabled
        self.nails_toggle_item.state = int(enabled)
        self.nails_status_item.title = nails_label(enabled)
        if enabled and not self.settings["nails_intro_seen"]:
            self.settings["nails_intro_seen"] = True
            send_notification(NOTIFICATION_TITLE, NAIL_INTRO)
        settings.save(self.settings)
        ipc.send_command("reload_settings")  # the camera process starts or stops looking for hands

    def set_nails_habit(self, level):
        self.settings["nails_habit"] = level
        for key, item in self.nails_habit_items.items():
            item.state = int(key == level)
        settings.save(self.settings)
        ipc.send_command("reload_settings")

    @property
    def timer_style(self):
        style = self.settings.get("timer_style")
        return style if style in STYLES else DOWN

    def set_timer_style(self, style):
        self.settings["timer_style"] = style
        for key, item in self.timer_style_items.items():
            item.state = int(key == style)
        settings.save(self.settings)
        self.update_focus_menu()

    def toggle_timer_menubar(self, _):
        self.settings["timer_in_menubar"] = not self.settings["timer_in_menubar"]
        self.timer_menubar_item.state = int(self.settings["timer_in_menubar"])
        settings.save(self.settings)

    def refresh_length_checks(self, slot):
        """Tick the preset that matches the saved length, or show the custom length on "Custom…"."""
        current = self.settings[slot]
        items = self.length_items[slot]
        is_custom = current not in items
        for key, item in items.items():
            item.state = int(is_custom) if key == "custom" else int(key == current)
        items["custom"].title = f"Custom… ({current} min)" if is_custom else "Custom…"

    def set_length(self, slot, minutes):
        """slot is "focus_minutes" or "break_minutes". A running session keeps its own length."""
        self.settings[slot] = minutes
        self.focus.set_lengths(**{slot: minutes})
        self.refresh_length_checks(slot)
        settings.save(self.settings)

    def custom_length(self, slot):
        what = "focus session" if slot == "focus_minutes" else "break"
        ok, minutes = dialogs.ask_minutes(f"How many minutes should a {what} last?", self.settings[slot])
        if not ok:
            return
        if not valid_minutes(minutes):
            send_notification(NOTIFICATION_TITLE,
                              f"Please enter a whole number of minutes from {MIN_MINUTES} to {MAX_MINUTES}.")
            return
        self.set_length(slot, minutes)

    def toggle_focus_auto(self, _):
        self.focus.auto_start = not self.focus.auto_start
        self.focus_auto_item.state = int(self.focus.auto_start)
        self.settings["focus_auto_start"] = self.focus.auto_start
        settings.save(self.settings)

    def toggle_music_preview(self, _):
        """Play (or stop) your focus music right now, e.g. to try a sound or the volume."""
        if self.focus.active:
            return  # the session already decides what plays
        self.music_preview = not self.music_preview

    def toggle_music(self, _):
        self.settings["music_enabled"] = not self.settings["music_enabled"]
        self.music_toggle_item.state = int(self.settings["music_enabled"])
        settings.save(self.settings)

    def set_music_choice(self, slot, key):
        """slot is "music_focus" or "music_break"."""
        if key == "folder" and not self.settings["music_folder"] and not self.choose_music_folder(None):
            return  # asked for a folder and none was chosen: leave the choice as it was
        self.settings[slot] = key
        for k, item in self.music_choice_items[slot].items():
            item.state = int(k == key)
        settings.save(self.settings)

    def set_music_volume(self, level):
        self.settings["music_volume"] = level
        self.music.set_volume(level)
        for v, item in self.music_volume_items.items():
            item.state = int(v == level)
        settings.save(self.settings)

    def choose_music_folder(self, _):
        folder = music.choose_folder()
        if not folder:
            return False
        count = len(music.list_tracks(folder))
        if not count:
            send_notification(NOTIFICATION_TITLE, "I couldn't find any songs (mp3, m4a, wav...) in that folder.")
            return False
        self.settings["music_folder"] = folder
        self.music.set_folder(folder)
        settings.save(self.settings)
        send_notification(NOTIFICATION_TITLE, f"Found {count} song{'s' if count != 1 else ''} in your music folder.")
        return True

    def update_water(self, status):
        enabled = self.settings["water_enabled"]
        self.water.tick(bool(status) and status.get("state") in PRESENT_STATES)
        glasses = glasses_today(self.settings, time.strftime("%Y-%m-%d"))
        # Only count a reminder as shown if the gate let it through; otherwise try again next second.
        if enabled and self.water.due and self.focus.state != BREAK and self.gate.allow("water"):
            send_notification("Slouchbuddy 💧", WATER_MESSAGES[glasses % len(WATER_MESSAGES)])
            self.water.restart()
        self.water_status_item.title = water_label(enabled, glasses, self.water.seconds_left)

    def drank_water(self, _):
        log_glass(self.settings, time.strftime("%Y-%m-%d"))
        self.water.restart()
        settings.save(self.settings)

    def toggle_water(self, _):
        self.settings["water_enabled"] = not self.settings["water_enabled"]
        self.water_toggle_item.state = int(self.settings["water_enabled"])
        self.water.restart()  # no stale countdown when it is switched back on
        settings.save(self.settings)

    def set_water_interval(self, minutes):
        self.settings["water_interval_minutes"] = minutes
        self.water.set_interval(minutes)
        for key, item in self.water_interval_items.items():
            item.state = int(key == minutes)
        settings.save(self.settings)

    def set_profile(self, name):
        self.gate.set_profile(name)
        self.brain.profile = self.gate.profile
        for key, item in self.profile_items.items():
            item.state = int(key == name)
        self.settings["notification_profile"] = name
        settings.save(self.settings)

    def snooze(self, seconds):
        """Silence notifications and chimes (monitoring continues). None = until tomorrow morning."""
        if seconds is None:
            self.gate.snooze_until_tomorrow()
        else:
            self.gate.snooze(seconds)

    def resume_notifications(self, _):
        self.gate.resume()

    def toggle_view(self, _):
        ipc.send_command("toggle")

    def toggle_pause(self, _):
        status = ipc.read_status()
        ipc.send_command("resume" if status and status["state"] == "paused" else "pause")

    def open_dashboard(self, _):
        if self.dashboard is None or self.dashboard.poll() is not None:
            self.dashboard = launcher.spawn_dashboard()
        webbrowser.open(f"http://localhost:{launcher.DASHBOARD_PORT}")

    def quit(self, _):
        self.music.shutdown()
        ipc.send_command("quit")
        for proc in (self.dashboard,):
            if proc is not None and proc.poll() is None:
                proc.terminate()
        if self.monitor is not None and self.monitor.poll() is None:
            try:
                self.monitor.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.monitor.terminate()
        rumps.quit_application()


def main():
    # Menu bar only: no Dock icon.
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

    NSApplication.sharedApplication().setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    PostureMenuBar().run()


if __name__ == "__main__":
    main()
