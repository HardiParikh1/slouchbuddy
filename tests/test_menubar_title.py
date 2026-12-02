import time

import pytest

pytest.importorskip("rumps", reason="menu bar app is macOS-only")

from slouchbuddy.menubar import title_for  # noqa: E402
from slouchbuddy import settings as settings_mod  # noqa: E402


def test_nothing_shown_when_not_running():
    assert title_for(None) == ""


def test_score_shown_for_good_and_bad():
    assert title_for({"state": "good", "score": 91}) == " 91"
    assert title_for({"state": "bad", "score": 40}) == " 40"


def test_no_score_for_other_states():
    assert title_for({"state": "paused", "score": None}) == ""
    assert title_for({"state": "uncalibrated", "score": None}) == ""


def bare_app(monkeypatch, gate, brain=None, status=None):
    """A PostureMenuBar without the real menu / monitor, with every collaborator stubbed."""
    from types import SimpleNamespace

    from slouchbuddy import menubar
    from slouchbuddy.buddy_brain import BuddyView
    from slouchbuddy.focus_session import FocusSession
    from slouchbuddy.water_reminder import WaterReminder

    calls = []
    monkeypatch.setattr(menubar, "send_notification", lambda title, msg: calls.append(("notify", msg)))
    monkeypatch.setattr(menubar, "play_alert_sound", lambda: calls.append(("chime",)))
    monkeypatch.setattr(menubar.settings, "save", lambda saved: None)
    monkeypatch.setattr(menubar.ipc, "read_status", lambda: status or {"state": "bad", "score": 40, "reasons": "Head Tilt"})

    app = object.__new__(menubar.PostureMenuBar)
    app.monitor = None
    app.brain = brain or SimpleNamespace(update=lambda s: BuddyView("happy"))
    app.status_item = SimpleNamespace(title="")
    app.view_item = SimpleNamespace(title="")
    app.pause_item = SimpleNamespace(title="")
    app.notif_status_item = SimpleNamespace(title="")
    app.resume_item = SimpleNamespace(title="", set_callback=lambda cb: None)
    app.water_status_item = SimpleNamespace(title="")
    app.water_toggle_item = SimpleNamespace(state=1)
    app.water_interval_items = {m: SimpleNamespace(state=0) for m in (30, 45, 60, 90)}
    app.mood, app.comment, app.comment_until = "sleeping", None, 0
    app.gate = gate
    app.focus = FocusSession(45, 10, clock=lambda: time.time())
    app.focus_status_item = SimpleNamespace(title="")
    for name in ("start", "stop", "extend", "skip"):
        setattr(app, f"focus_{name}_item", SimpleNamespace(set_callback=lambda cb: None))
    app.focus_auto_item = SimpleNamespace(state=0)
    monkeypatch.setattr(menubar.ipc, "send_command", lambda name: calls.append(("command", name)))
    app.music_targets = []
    app.music = SimpleNamespace(
        set_target=app.music_targets.append, status_text=lambda: "♪ test", volume=0.4,
        set_volume=lambda v: None, set_folder=lambda f: app.music_targets.append(("folder", f)),
    )
    app.music_status_item = SimpleNamespace(title="")
    app.music_toggle_item = SimpleNamespace(state=1)
    app.length_items = {slot: {**{m: SimpleNamespace(state=0) for m in presets}, "custom": SimpleNamespace(state=0, title="Custom…")}
                        for slot, presets in (("focus_minutes", (25, 30, 45, 60, 90)), ("break_minutes", (5, 10, 15, 20)))}
    app.timer_style_items = {"down": SimpleNamespace(state=0), "up": SimpleNamespace(state=0)}
    app.timer_menubar_item = SimpleNamespace(state=1)
    app._nail_seen = None
    app.nails_status_item = SimpleNamespace(title="")
    app.nails_toggle_item = SimpleNamespace(state=0)
    app.nails_habit_items = {k: SimpleNamespace(state=0) for k in ("low", "medium", "high")}
    app.music_play_item = SimpleNamespace(title="")
    app.music_preview = False
    app.music_choice_items = {slot: {k: SimpleNamespace(state=0) for k, _ in menubar.music.CHOICES}
                              for slot in ("music_focus", "music_break")}
    app.music_volume_items = {v: SimpleNamespace(state=0) for v in menubar.music.VOLUME_CHOICES}
    app.settings = {**settings_mod.DEFAULTS, "water_today": {"date": "", "count": 0}}
    app.water = WaterReminder(60, clock=lambda: 0)
    return app, calls


def test_nudge_sends_notification_then_chime_together(monkeypatch):
    import itertools
    from types import SimpleNamespace

    from slouchbuddy.buddy_brain import BuddyView
    from slouchbuddy.notify_gate import NotificationGate

    ticks = itertools.count(1)  # each gate check happens "hours" after the last: never rate-limited
    views = iter([BuddyView("slouching", "Your head is tilting.", alert=True, kind="slouch"),
                  BuddyView("happy", "Nice, much better!", alert=False, kind="praise")])
    gate = NotificationGate(clock=lambda: time.time() + 10_000 * next(ticks))
    app, calls = bare_app(monkeypatch, gate, brain=SimpleNamespace(update=lambda status: next(views)))

    app.refresh(None)
    assert calls == [("notify", "Your head is tilting."), ("chime",)]

    calls.clear()
    app.refresh(None)  # praise: notification only, no chime
    assert calls == [("notify", "Nice, much better!")]


def test_snoozed_nudge_shows_no_notification_and_no_chime(monkeypatch):
    from types import SimpleNamespace

    from slouchbuddy.buddy_brain import BuddyView
    from slouchbuddy.notify_gate import NotificationGate

    brain = SimpleNamespace(update=lambda status: BuddyView("slouching", "Chin back.", alert=True, kind="slouch"))
    app, calls = bare_app(monkeypatch, NotificationGate(), brain=brain)
    app.snooze(15 * 60)

    app.refresh(None)
    assert calls == []
    assert app.title == " 40"  # the Zzz is drawn on the koala icon, not added to the text
    assert app.notif_status_item.title.startswith("Snoozed until")


class FakeClock:
    now = 5_000.0

    def __call__(self):
        return self.now


def water_app(monkeypatch, status=None):
    from slouchbuddy.notify_gate import NotificationGate
    from slouchbuddy.water_reminder import WaterReminder

    clock = FakeClock()
    app, calls = bare_app(monkeypatch, NotificationGate(clock=clock), status={"state": "good", "score": 95, **(status or {})})
    app.water = WaterReminder(30, clock=clock)
    return app, calls, clock


def run_seconds(app, clock, seconds):
    for _ in range(seconds):
        clock.now += 1
        app.refresh(None)


def test_water_reminder_fires_after_the_interval_at_the_desk(monkeypatch):
    app, calls, clock = water_app(monkeypatch)
    run_seconds(app, clock, 30 * 60 - 5)
    assert calls == []
    run_seconds(app, clock, 10)
    assert [c[0] for c in calls] == ["notify"] and "water" in calls[0][1].lower()
    run_seconds(app, clock, 60)
    assert len(calls) == 1  # not again until the next interval


def test_water_timer_does_not_run_while_away(monkeypatch):
    app, calls, clock = water_app(monkeypatch, status={"state": "no_pose"})
    run_seconds(app, clock, 60 * 60)
    assert calls == []


def test_water_reminder_waits_through_a_snooze_then_fires(monkeypatch):
    app, calls, clock = water_app(monkeypatch)
    app.snooze(3600)
    run_seconds(app, clock, 40 * 60)
    assert calls == []
    clock.now += 3600
    app.refresh(None)
    assert len(calls) == 1


def test_water_reminder_off_stays_silent(monkeypatch):
    app, calls, clock = water_app(monkeypatch)
    app.settings["water_enabled"] = False
    run_seconds(app, clock, 60 * 60)
    assert calls == []
    assert "reminders off" in app.water_status_item.title


def test_drinking_counts_a_glass_and_restarts_the_timer(monkeypatch):
    app, calls, clock = water_app(monkeypatch)
    run_seconds(app, clock, 29 * 60)
    app.drank_water(None)
    run_seconds(app, clock, 5 * 60)
    assert calls == []
    assert "1 glass today" in app.water_status_item.title


def test_toggle_and_interval_are_saved_in_settings(monkeypatch):
    app, _, _ = water_app(monkeypatch)
    app.toggle_water(None)
    assert app.settings["water_enabled"] is False and app.water_toggle_item.state == 0
    app.set_water_interval(45)
    assert app.settings["water_interval_minutes"] == 45 and app.water.interval == 45 * 60
    assert app.water_interval_items[45].state == 1 and app.water_interval_items[60].state == 0


def test_water_label_wording():
    from slouchbuddy.menubar import water_label

    assert water_label(True, 0, 1500) == "💧 0 glasses today · next in 25 min"
    assert water_label(True, 1, 20) == "💧 1 glass today · next in 1 min"
    assert water_label(False, 3, 0) == "💧 3 glasses today · reminders off"


# --- focus sessions ------------------------------------------------------------------

def focus_app(monkeypatch, state="good", calibrated=True, brain=None):
    from slouchbuddy.focus_session import FocusSession
    from slouchbuddy.notify_gate import NotificationGate

    clock = FakeClock()
    status = {"state": state, "score": 95, "calibrated": calibrated}
    app, calls = bare_app(monkeypatch, NotificationGate(clock=clock), brain=brain, status=status)
    app.focus = FocusSession(45, 10, clock=clock)
    app.water.__init__(60, clock=clock)
    return app, calls, clock, status


def test_start_focus_needs_calibration(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch, calibrated=False)
    app.start_focus(None)
    assert not app.focus.active
    assert len(calls) == 1 and "Calibrate" in calls[0][1]


def test_focus_session_runs_into_a_break_with_chime_and_notification(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch)
    app.start_focus(None)
    assert app.focus.active and ("command", "break") in calls
    calls.clear()
    run_seconds(app, clock, 45 * 60 + 2)
    assert ("chime",) in calls and any(c[0] == "notify" and "Break time" in c[1] for c in calls)
    assert app.focus.state == "break"


def test_break_counts_only_while_away_then_ends_with_a_real_break(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch)
    app.start_focus(None)
    run_seconds(app, clock, 45 * 60 + 2)
    calls.clear()
    status["state"] = "no_pose"  # left the desk
    run_seconds(app, clock, 10 * 60 + 15)
    assert any(c[0] == "notify" and "Break's over" in c[1] for c in calls)
    assert ("command", "break") in calls and not app.focus.active


def test_posture_and_water_stay_quiet_during_a_break(monkeypatch):
    from slouchbuddy.buddy_brain import BuddyView

    brain = type("B", (), {"update": lambda self, s: BuddyView("slouching", "Chin back.", alert=True, kind="slouch")})()
    app, calls, clock, status = focus_app(monkeypatch, brain=brain)
    app.start_focus(None)
    run_seconds(app, clock, 45 * 60 + 2)
    calls.clear()
    status["state"] = "bad"
    app.water._present_seconds = 10_000  # water is due, but we're on a break
    run_seconds(app, clock, 20)
    assert not any(c[0] == "notify" and ("Chin" in c[1] or "water" in c[1].lower()) for c in calls)


def test_plain_break_reminder_is_replaced_while_a_session_runs(monkeypatch):
    from slouchbuddy.buddy_brain import BuddyView

    brain = type("B", (), {"update": lambda self, s: BuddyView("coffee", "Time for a break!", alert=True, kind="break")})()
    app, calls, clock, status = focus_app(monkeypatch, brain=brain)
    app.start_focus(None)
    calls.clear()
    app.refresh(None)
    assert calls == []


def test_title_shows_the_countdown_and_menu_is_saved(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch)
    app.start_focus(None)
    run_seconds(app, clock, 60)
    assert app.title == " 95 · 44m" and app.focus_status_item.title == "Focus: 44:00 left"
    app.toggle_focus_auto(None)
    assert app.settings["focus_auto_start"] is True and app.focus.auto_start is True


# --- music ---------------------------------------------------------------------------

def test_music_follows_the_focus_session(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch)
    app.settings.update(music_focus="jazz", music_break="rain")
    app.refresh(None)
    assert app.music_targets[-1] is None  # no session: silence
    app.start_focus(None)
    app.refresh(None)
    assert app.music_targets[-1] == "jazz"
    run_seconds(app, clock, 45 * 60 + 2)
    assert app.music_targets[-1] == "rain"
    assert app.music_status_item.title == "♪ test"
    app.settings["music_enabled"] = False
    app.refresh(None)
    assert app.music_targets[-1] is None


def test_music_choices_volume_and_toggle_are_saved(monkeypatch):
    app, _, _, _ = focus_app(monkeypatch)
    app.set_music_choice("music_break", "piano")
    assert app.settings["music_break"] == "piano"
    assert app.music_choice_items["music_break"]["piano"].state == 1
    assert app.music_choice_items["music_break"]["off"].state == 0
    app.set_music_volume(0.8)
    assert app.settings["music_volume"] == 0.8 and app.music_volume_items[0.8].state == 1
    app.toggle_music(None)
    assert app.settings["music_enabled"] is False and app.music_toggle_item.state == 0


def test_picking_my_music_folder_asks_for_a_folder_with_songs(monkeypatch, tmp_path):
    app, calls, _, _ = focus_app(monkeypatch)
    monkeypatch.setattr(menubar_music(), "choose_folder", lambda: "")  # dialog cancelled
    app.set_music_choice("music_focus", "folder")
    assert app.settings["music_focus"] != "folder"

    (tmp_path / "song.mp3").write_bytes(b"x")
    monkeypatch.setattr(menubar_music(), "choose_folder", lambda: str(tmp_path))
    app.set_music_choice("music_focus", "folder")
    assert app.settings["music_focus"] == "folder" and app.settings["music_folder"] == str(tmp_path)
    assert ("folder", str(tmp_path)) in app.music_targets
    assert any("Found 1 song" in c[1] for c in calls if c[0] == "notify")


def test_a_folder_without_songs_is_refused(monkeypatch, tmp_path):
    app, calls, _, _ = focus_app(monkeypatch)
    monkeypatch.setattr(menubar_music(), "choose_folder", lambda: str(tmp_path))
    assert app.choose_music_folder(None) is False
    assert app.settings["music_folder"] == "" and any("couldn't find any songs" in c[1] for c in calls)


def test_play_music_now_works_outside_a_session_and_a_session_takes_over(monkeypatch):
    app, _, clock, _ = focus_app(monkeypatch)
    app.settings.update(music_focus="piano", music_break="rain")
    app.toggle_music_preview(None)
    app.refresh(None)
    assert app.music_targets[-1] == "piano" and app.music_play_item.title == "Stop music"
    app.toggle_music_preview(None)
    app.refresh(None)
    assert app.music_targets[-1] is None and app.music_play_item.title == "Play music now"

    app.toggle_music_preview(None)
    app.start_focus(None)
    app.refresh(None)  # the session begins: it decides what plays, and the preview is over
    assert app.music_preview is False and app.music_targets[-1] == "piano"
    run_seconds(app, clock, 45 * 60 + 2)
    assert app.music_targets[-1] == "rain"


# --- session length and timer display ------------------------------------------------

def test_choosing_a_session_length_is_saved_and_used_by_the_next_session(monkeypatch):
    app, calls, clock, _ = focus_app(monkeypatch)
    app.set_length("focus_minutes", 25)
    app.set_length("break_minutes", 15)
    assert app.settings["focus_minutes"] == 25 and app.settings["break_minutes"] == 15
    assert app.length_items["focus_minutes"][25].state == 1 and app.length_items["focus_minutes"][45].state == 0
    assert app.length_items["focus_minutes"]["custom"].state == 0
    app.start_focus(None)
    assert app.focus_status_item.title == "Focus: 25:00 left"


def test_custom_length_asks_validates_and_shows_on_the_custom_item(monkeypatch):
    from slouchbuddy import menubar

    app, calls, _, _ = focus_app(monkeypatch)
    monkeypatch.setattr(menubar.dialogs, "ask_minutes", lambda prompt, default: (True, 50))
    app.custom_length("focus_minutes")
    assert app.settings["focus_minutes"] == 50
    custom = app.length_items["focus_minutes"]["custom"]
    assert custom.state == 1 and custom.title == "Custom… (50 min)"
    assert all(i.state == 0 for k, i in app.length_items["focus_minutes"].items() if k != "custom")

    monkeypatch.setattr(menubar.dialogs, "ask_minutes", lambda prompt, default: (True, 9999))
    app.custom_length("focus_minutes")
    assert app.settings["focus_minutes"] == 50 and any("whole number" in c[1] for c in calls if c[0] == "notify")

    calls.clear()
    monkeypatch.setattr(menubar.dialogs, "ask_minutes", lambda prompt, default: (True, None))  # typed text
    app.custom_length("break_minutes")
    assert any("whole number" in c[1] for c in calls)

    monkeypatch.setattr(menubar.dialogs, "ask_minutes", lambda prompt, default: (False, None))  # cancelled
    calls.clear()
    app.custom_length("break_minutes")
    assert calls == [] and app.settings["break_minutes"] == 10


def test_back_to_a_preset_clears_the_custom_item(monkeypatch):
    app, _, _, _ = focus_app(monkeypatch)
    app.settings["focus_minutes"] = 50
    app.refresh_length_checks("focus_minutes")
    app.set_length("focus_minutes", 60)
    custom = app.length_items["focus_minutes"]["custom"]
    assert custom.state == 0 and custom.title == "Custom…" and app.length_items["focus_minutes"][60].state == 1


def test_timer_can_count_up_and_be_hidden_from_the_menu_bar(monkeypatch):
    app, calls, clock, status = focus_app(monkeypatch)
    app.start_focus(None)
    run_seconds(app, clock, 12 * 60)
    assert app.title == " 95 · 33m"  # counting down is the default

    app.set_timer_style("up")
    app.refresh(None)
    assert app.title == " 95 · 12/45m"
    assert app.timer_style_items["up"].state == 1 and app.timer_style_items["down"].state == 0
    assert app.settings["timer_style"] == "up"
    assert "Focus: 12:0" in app.focus_status_item.title and "of 45:00" in app.focus_status_item.title

    app.toggle_timer_menubar(None)
    app.refresh(None)
    assert app.settings["timer_in_menubar"] is False and app.timer_menubar_item.state == 0
    assert app.title == " 95"  # nothing added to the menu bar...
    assert "of 45:00" in app.status_item.title  # ...but the menu's first line still shows the timer


def test_a_bad_saved_timer_style_falls_back_to_counting_down(monkeypatch):
    app, _, _, _ = focus_app(monkeypatch)
    app.settings["timer_style"] = "sideways"
    assert app.timer_style == "down"


# --- nail biting ---------------------------------------------------------------------

def nail_app(monkeypatch, enabled=True):
    app, calls, clock, status = focus_app(monkeypatch)
    app.settings["nails_enabled"] = enabled
    return app, calls, clock, status


def test_toggling_nail_watch_saves_tells_the_monitor_and_explains_once(monkeypatch):
    app, calls, _, _ = nail_app(monkeypatch, enabled=False)
    app.toggle_nails(None)
    assert app.settings["nails_enabled"] is True and app.nails_toggle_item.state == 1
    assert ("command", "reload_settings") in calls
    assert any("beta" in c[1] for c in calls if c[0] == "notify")  # the intro, with its limits

    calls.clear()
    app.toggle_nails(None)  # off
    app.toggle_nails(None)  # on again: no second lecture
    assert app.settings["nails_enabled"] is True
    assert not any(c[0] == "notify" for c in calls)
    assert calls.count(("command", "reload_settings")) == 2


def test_habit_level_is_saved_and_sent_to_the_monitor(monkeypatch):
    app, calls, _, _ = nail_app(monkeypatch)
    app.set_nails_habit("high")
    assert app.settings["nails_habit"] == "high"
    assert app.nails_habit_items["high"].state == 1 and app.nails_habit_items["medium"].state == 0
    assert ("command", "reload_settings") in calls


def test_new_nail_alert_notifies_with_a_chime(monkeypatch):
    app, calls, clock, _ = nail_app(monkeypatch)
    app.update_nails({"nail_alerts": 4})  # first status seen: just the baseline
    assert calls == []
    app.update_nails({"nail_alerts": 4})
    assert calls == []
    app.update_nails({"nail_alerts": 5})
    assert [c[0] for c in calls] == ["notify", "chime"]


def test_a_nail_alert_is_not_swallowed_by_a_notification_that_just_went_out(monkeypatch):
    app, calls, clock, _ = nail_app(monkeypatch)
    app.settings["notification_profile"] = "quiet"
    app.gate.set_profile("quiet")  # 5 minutes between ordinary notifications
    assert app.gate.allow("slouch")  # one just went out
    app.update_nails({"nail_alerts": 0})
    app.update_nails({"nail_alerts": 1})
    assert [c[0] for c in calls] == ["notify", "chime"]


def test_nail_alerts_are_ignored_when_off_snoozed_or_on_a_break(monkeypatch):
    app, calls, clock, _ = nail_app(monkeypatch, enabled=False)
    app.update_nails({"nail_alerts": 0})
    app.update_nails({"nail_alerts": 1})
    assert calls == []

    app, calls, clock, _ = nail_app(monkeypatch)
    app.update_nails({"nail_alerts": 0})
    app.snooze(900)
    app.update_nails({"nail_alerts": 1})
    assert calls == []

    app, calls, clock, status = nail_app(monkeypatch)
    app.start_focus(None)
    run_seconds(app, clock, 45 * 60 + 2)
    calls.clear()
    app.update_nails({"nail_alerts": 0})
    app.update_nails({"nail_alerts": 1})
    assert not any(c[0] == "notify" for c in calls)


def test_a_restarted_monitor_resets_the_baseline_without_a_false_alert(monkeypatch):
    app, calls, _, _ = nail_app(monkeypatch)
    app.update_nails({"nail_alerts": 7})
    app.update_nails({"nail_alerts": 0})  # monitor restarted
    assert calls == []
    app.update_nails({"nail_alerts": 1})
    assert [c[0] for c in calls] == ["notify", "chime"]


def test_missing_counter_is_ignored(monkeypatch):
    app, calls, _, _ = nail_app(monkeypatch)
    app.update_nails(None)
    app.update_nails({"state": "good"})
    assert calls == [] and app._nail_seen is None


def menubar_music():
    from slouchbuddy import menubar

    return menubar.music
