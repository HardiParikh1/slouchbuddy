"""The desk buddy: a koala that sits in the top-right corner of your screen and reacts to
your posture. This is the front end for Windows and Linux (macOS has the menu bar koala).

    slouchbuddy buddy

Drag it anywhere; right-click for the menu (focus sessions, music, water, nail-biting watch,
notification settings and snooze). Needs the background monitor, which it starts itself unless one
is already running (e.g. from the macOS menu bar app).

All the behaviour lives in coordinator.py; this file only draws the card and the menus.
"""
import argparse
import os
import time
import tkinter as tk
import traceback
import webbrowser
from tkinter import filedialog, simpledialog

from PIL import Image, ImageTk

from slouchbuddy import buddy_brain as brain_mod
from slouchbuddy import config, ipc, koala, launcher, music
from slouchbuddy.audio_backend import default_backend
from slouchbuddy.coordinator import NAIL_HABIT_LABELS, Coordinator, Effects, Frame
from slouchbuddy.focus_session import (
    BREAK, BREAK_PRESETS, DOWN, FOCUS, FOCUS_PRESETS, MAX_MINUTES, MIN_MINUTES, UP,
)
from slouchbuddy.nail_biting import habit_or_default
from slouchbuddy.notifications import play_alert_sound
from slouchbuddy.notify_gate import PROFILES, SNOOZE_CHOICES
from slouchbuddy.wake_reminder import TICK_SECONDS
from slouchbuddy.water_reminder import INTERVAL_CHOICES_MIN

KOALA_SIZE = 170
WIDTH = 230
KOALA_HEIGHT = KOALA_SIZE + 16  # card height with just the koala
TIMER_HEIGHT = 24  # the row under the koala that shows the focus timer
BUBBLE_HEIGHT = 84
CARD = (253, 246, 236)  # warm off-white card behind the koala
CARD_HEX = "#fdf6ec"
POLL_MS = 500
FRAME_MS = 110  # ~9 fps is smooth enough and keeps CPU use low
MUSIC_TICK_MS = 100  # music fades need a faster beat than the status poll
MESSAGE_SECONDS = 9
LONG_MESSAGE_EXTRA_SECONDS = 4  # longer messages stay up a little longer
TOP_MARGIN = 34  # clear the macOS menu bar
RIGHT_MARGIN = 16
INK = "#353b44"


def window_position(screen_w, width=WIDTH):
    """Top-right corner of the screen."""
    return screen_w - width - RIGHT_MARGIN, TOP_MARGIN


def message_seconds(text):
    return MESSAGE_SECONDS + (LONG_MESSAGE_EXTRA_SECONDS if len(text) > 80 else 0)


class CardEffects(Effects):
    """How the coordinator reaches the user on the card: a speech bubble, the chime and dialogs."""

    def __init__(self, window):
        self.window = window

    def deliver(self, text, kind, chime):
        self.window.say(text)
        if chime:
            play_alert_sound()  # the bubble and the chime appear together

    def tell(self, text):
        self.window.say(text)

    def send_command(self, name):
        ipc.send_command(name)

    def ask_minutes(self, prompt, default):
        value = simpledialog.askinteger("Slouchbuddy", prompt, initialvalue=default, minvalue=MIN_MINUTES,
                                        maxvalue=MAX_MINUTES, parent=self.window.root)
        return (False, None) if value is None else (True, value)

    def choose_folder(self):
        return filedialog.askdirectory(parent=self.window.root, title="Choose the folder with your music") or ""


class BuddyWindow:
    def __init__(self, own_monitor):
        self.root = tk.Tk()
        self.root.title("Slouchbuddy")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        x, y = window_position(self.root.winfo_screenwidth())
        self.height = KOALA_HEIGHT
        self.root.geometry(f"{WIDTH}x{self.height}+{x}+{y}")
        self.root.config(bg=CARD_HEX)

        # A solid card (no transparency tricks) so it renders the same on every OS.
        self.canvas = tk.Canvas(self.root, width=WIDTH, height=KOALA_HEIGHT + TIMER_HEIGHT + BUBBLE_HEIGHT,
                                bg=CARD_HEX, highlightthickness=2, highlightbackground=INK)
        self.canvas.pack(fill="both", expand=True)

        player = music.MusicController(default_backend(), os.path.join(config.DATA_ROOT, "data", "music"))
        self.coord = Coordinator(CardEffects(self), player)
        self.frame = Frame(brain_mod.SLEEPING)
        self.mood = brain_mod.SLEEPING
        self.message = None
        self.message_until = 0
        self.status = None
        self.monitor = launcher.spawn_monitor() if own_monitor and ipc.read_status() is None else None
        self.dashboard = None
        self._photo = None
        self._drag = (0, 0)
        self.menu = None
        self._menu_vars = []  # tk variables must stay referenced or the menu's ticks vanish

        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        for right_click in ("<Button-2>", "<Button-3>", "<Control-Button-1>"):
            self.canvas.bind(right_click, self._show_menu)

        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self._poll()
        self._animate()
        self._music_tick()
        self._wake_tick()

    # --- window plumbing -------------------------------------------------
    def _start_drag(self, event):
        self._drag = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event):
        self.root.geometry(f"+{event.x_root - self._drag[0]}+{event.y_root - self._drag[1]}")

    def _toggle_pause(self):
        paused = bool(self.status and self.status.get("state") == "paused")
        ipc.send_command("resume" if paused else "pause")

    def _open_dashboard(self):
        if self.dashboard is None or self.dashboard.poll() is not None:
            self.dashboard = launcher.spawn_dashboard()
        webbrowser.open(f"http://localhost:{launcher.DASHBOARD_PORT}")

    def quit(self):
        self.coord.shutdown()
        if self.monitor is not None and self.monitor.poll() is None:
            ipc.send_command("quit")
            try:
                self.monitor.wait(timeout=3)
            except Exception:
                self.monitor.terminate()
        if self.dashboard is not None and self.dashboard.poll() is None:
            self.dashboard.terminate()
        self.root.destroy()

    # --- behaviour -------------------------------------------------------
    def say(self, text):
        self.message = text
        self.message_until = time.time() + message_seconds(text)

    def _every(self, milliseconds, step):
        """Run `step` now and then repeat it for as long as the window lives. One bad pass is
        printed and skipped, so a hiccup (say, an audio error) can't stop the card for good."""
        try:
            step()
        except Exception:
            traceback.print_exc()
        self.root.after(milliseconds, lambda: self._every(milliseconds, step))

    def _poll(self):
        self._every(POLL_MS, self._poll_once)

    def _poll_once(self):
        self.status = ipc.read_status()
        self.frame = self.coord.update(self.status)
        self.mood = self.frame.mood

    def _music_tick(self):
        self._every(MUSIC_TICK_MS, self.coord.tick_music)

    def _wake_tick(self):
        self._every(TICK_SECONDS * 1000, self.coord.check_wake)

    def _animate(self):
        self._every(FRAME_MS, lambda: self._draw(time.time()))

    # --- drawing ---------------------------------------------------------
    def _draw(self, t):
        img = koala.render(self.mood, t=t, size=KOALA_SIZE, supersample=2, snoozed=self.frame.snoozed)
        card = Image.new("RGB", img.size, CARD)
        card.paste(img, mask=img.getchannel("A"))
        self._photo = ImageTk.PhotoImage(card)  # keep a reference or Tk garbage-collects it

        showing = bool(self.message and time.time() < self.message_until)
        timer_height = TIMER_HEIGHT if self.frame.timer_text else 0
        wanted = KOALA_HEIGHT + timer_height + (BUBBLE_HEIGHT if showing else 0)
        if wanted != self.height:  # grow/shrink the card downward so the koala stays put
            self.height = wanted
            self.root.geometry(f"{WIDTH}x{wanted}")

        c = self.canvas
        c.delete("all")
        c.create_image(WIDTH // 2, 8, image=self._photo, anchor="n")
        if timer_height:
            c.create_text(WIDTH // 2, KOALA_HEIGHT + timer_height // 2 - 6, text=self.frame.timer_text,
                          fill=INK, font=("Helvetica", 12, "bold"))
        if showing:
            top = KOALA_HEIGHT + timer_height
            c.create_text(WIDTH // 2, top + BUBBLE_HEIGHT // 2 - 4, text=self.message,
                          width=WIDTH - 36, fill=INK, font=("Helvetica", 12), justify="center")

    # --- the right-click menu ----------------------------------------------
    # The menu is rebuilt every time it opens, so its ticks and status lines always match the
    # current state (no stale checkmarks to keep in sync).
    def _show_menu(self, event):
        self._build_menu()
        self.menu.tk_popup(event.x_root, event.y_root)

    def _submenu(self, parent, label):
        menu = tk.Menu(parent, tearoff=0)
        parent.add_cascade(label=label, menu=menu)
        return menu

    @staticmethod
    def _status_line(menu, text):
        menu.add_command(label=text, state="disabled")

    def _radio(self, menu, items, current, command):
        """A group of radio items [(value, label)]; calls command(value) when one is picked."""
        var = tk.StringVar(master=self.root, value=str(current))
        self._menu_vars.append(var)
        for value, label in items:
            menu.add_radiobutton(label=label, variable=var, value=str(value),
                                 command=lambda v=value: command(v))

    def _check(self, menu, label, value, command):
        var = tk.BooleanVar(master=self.root, value=bool(value))
        self._menu_vars.append(var)
        menu.add_checkbutton(label=label, variable=var, command=command)

    def _build_menu(self):
        if self.menu is not None:
            self.menu.destroy()
        self._menu_vars = []
        c = self.coord
        paused = bool(self.status and self.status.get("state") == "paused")
        menu = self.menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label="Calibrate (sit upright first)", command=lambda: ipc.send_command("calibrate"))
        menu.add_command(label="I took a break", command=lambda: ipc.send_command("break"))
        menu.add_command(label="Resume monitoring" if paused else "Pause monitoring", command=self._toggle_pause)
        menu.add_command(label="Show / hide camera view", command=lambda: ipc.send_command("toggle"))
        menu.add_separator()
        self._build_focus_menu(self._submenu(menu, "Focus session"))
        self._build_music_menu(self._submenu(menu, "Music"))
        self._build_water_menu(self._submenu(menu, "Water"))
        self._build_nails_menu(self._submenu(menu, "Nail biting (beta)"))
        self._build_notifications_menu(self._submenu(menu, "Notifications"))
        menu.add_separator()
        menu.add_command(label="Open dashboard", command=self._open_dashboard)
        menu.add_separator()
        menu.add_command(label="Quit buddy", command=self.quit)

    def _build_focus_menu(self, menu):
        c, f = self.coord, self.coord.focus
        self._status_line(menu, c.focus_status())
        menu.add_separator()
        enabled = lambda ok: "normal" if ok else "disabled"  # noqa: E731
        menu.add_command(label="Start focus session", command=c.start_focus, state=enabled(not f.active))
        menu.add_command(label="+5 minutes of focus", command=c.extend_focus, state=enabled(f.state == FOCUS))
        menu.add_command(label="Skip break", command=c.skip_break, state=enabled(f.state == BREAK))
        menu.add_command(label="Stop session", command=c.stop_focus, state=enabled(f.active))
        menu.add_separator()
        for slot, title, presets in (("focus_minutes", "Focus length", FOCUS_PRESETS),
                                     ("break_minutes", "Break length", BREAK_PRESETS)):
            current = c.settings[slot]
            custom = current not in presets
            items = [(m, f"{m} minutes") for m in presets]
            items.append(("custom", f"Custom… ({current} min)" if custom else "Custom…"))
            self._radio(self._submenu(menu, title), items, "custom" if custom else current,
                        lambda v, sl=slot: c.custom_length(sl) if v == "custom" else c.set_length(sl, v))
        timer = self._submenu(menu, "Timer display")
        self._radio(timer, ((DOWN, "Count down (time left)"), (UP, "Count up (time so far)")),
                    c.timer_style, c.set_timer_style)
        timer.add_separator()
        self._check(timer, "Show timer on the card", c.settings["timer_in_menubar"], c.toggle_timer_display)
        menu.add_separator()
        self._check(menu, "Auto-start next session after a break", f.auto_start, c.toggle_focus_auto)

    def _build_music_menu(self, menu):
        c = self.coord
        self._status_line(menu, c.music.status_text())
        menu.add_command(label="Stop music" if c.music_preview else "Play music now",
                         command=c.toggle_music_preview, state="disabled" if c.focus.active else "normal")
        self._check(menu, "Play music during sessions", c.settings["music_enabled"], c.toggle_music)
        menu.add_separator()
        for slot, title in (("music_focus", "Focus music"), ("music_break", "Break music")):
            default = music.DEFAULT_FOCUS if slot == "music_focus" else music.DEFAULT_BREAK
            self._radio(self._submenu(menu, title), music.CHOICES, music.choice_or(c.settings[slot], default),
                        lambda key, sl=slot: c.set_music_choice(sl, key))
        self._radio(self._submenu(menu, "Volume"),
                    [(level, f"{round(level * 100)}%") for level in music.VOLUME_CHOICES],
                    c.music.volume, c.set_music_volume)
        menu.add_command(label="Choose my music folder…", command=c.choose_music_folder)

    def _build_water_menu(self, menu):
        c = self.coord
        self._status_line(menu, "💧 " + c.water_status())
        menu.add_command(label="I drank water", command=c.drank_water)
        menu.add_separator()
        self._check(menu, "Remind me to drink water", c.settings["water_enabled"], c.toggle_water)
        self._radio(menu, [(m, f"Every {m} minutes") for m in INTERVAL_CHOICES_MIN],
                    c.water.interval // 60, c.set_water_interval)

    def _build_nails_menu(self, menu):
        c = self.coord
        self._status_line(menu, c.nails_status())
        self._check(menu, "Watch for nail biting", c.settings["nails_enabled"], c.toggle_nails)
        menu.add_separator()
        self._status_line(menu, "If my hand stays at my mouth, remind me:")
        self._radio(menu, NAIL_HABIT_LABELS, habit_or_default(c.settings["nails_habit"]), c.set_nails_habit)

    def _build_notifications_menu(self, menu):
        c = self.coord
        self._status_line(menu, c.snooze_status())
        menu.add_separator()
        self._radio(menu, [(name, name.capitalize()) for name in PROFILES], c.gate.profile_name, c.set_profile)
        menu.add_separator()
        for seconds, label in SNOOZE_CHOICES:
            menu.add_command(label=label, command=lambda s=seconds: c.snooze(s))
        menu.add_command(label="Snooze until tomorrow", command=lambda: c.snooze(None))
        menu.add_separator()
        menu.add_command(label="Resume now", command=c.resume_notifications,
                         state="normal" if c.gate.snoozed_until else "disabled")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Slouchbuddy desk buddy")
    parser.add_argument("--no-monitor", action="store_true", help="don't start the background monitor")
    args = parser.parse_args(argv)
    BuddyWindow(own_monitor=not args.no_monitor).root.mainloop()


if __name__ == "__main__":
    main()
