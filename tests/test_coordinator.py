import copy

from slouchbuddy import music, settings
from slouchbuddy.coordinator import CALIBRATE_FIRST, NAIL_INTRO, Coordinator, Effects, Frame, snooze_label


class Clock:
    now = 1_000_000.0

    def __call__(self):
        return self.now


class FakeEffects(Effects):
    def __init__(self):
        self.delivered, self.told, self.commands = [], [], []
        self.minutes_answer = (False, None)
        self.folder_answer = ""

    def deliver(self, text, kind, chime):
        self.delivered.append((kind, text, chime))

    def tell(self, text):
        self.told.append(text)

    def send_command(self, name):
        self.commands.append(name)

    def ask_minutes(self, prompt, default):
        return self.minutes_answer

    def choose_folder(self):
        return self.folder_answer

    def kinds(self):
        return [k for k, _, _ in self.delivered]

    def of(self, kind):
        return [d for d in self.delivered if d[0] == kind]


class FakeMusic:
    _extensions = music.AUDIO_EXTENSIONS

    def __init__(self):
        self.targets, self.volume, self.folder, self.ticks, self.stopped = [], None, None, 0, False

    def set_target(self, key):
        self.targets.append(key)

    def set_volume(self, v):
        self.volume = v

    def set_folder(self, f):
        self.folder = f

    def tick(self):
        self.ticks += 1

    def shutdown(self):
        self.stopped = True


GOOD = {"state": "good", "score": 95, "calibrated": True}
BAD = {"state": "bad", "score": 40, "reasons": "Head Tilt", "calibrated": True}
AWAY = {"state": "no_pose", "calibrated": True}


def make(**overrides):
    clock, effects, player, saves = Clock(), FakeEffects(), FakeMusic(), []
    saved = {**copy.deepcopy(settings.DEFAULTS), **overrides}
    coord = Coordinator(effects, player, saved=saved, clock=clock, save=lambda s: saves.append(copy.deepcopy(s)))
    return coord, effects, player, clock, saves


def run(coord, clock, status, seconds):
    frame = None
    for _ in range(seconds):
        clock.now += 1
        frame = coord.update(status)
    return frame


# --- basics ------------------------------------------------------------------------------

def test_startup_applies_saved_music_settings_and_returns_a_frame():
    coord, effects, player, clock, _ = make(music_volume=0.8, music_folder="/music")
    assert player.volume == 0.8 and player.folder == "/music"
    frame = coord.update(None)
    assert isinstance(frame, Frame) and frame.mood == "sleeping" and not frame.snoozed and frame.timer_text == ""


def test_a_sustained_slouch_is_delivered_once_with_a_chime():
    coord, effects, _, clock, _ = make()
    frame = run(coord, clock, BAD, 40)  # Normal profile: warns after 30 s
    assert effects.delivered == [("slouch", "Your head is tilting. Straighten up.", True)]
    assert frame.mood == "worried"


def test_snooze_silences_everything_and_shows_in_the_frame():
    coord, effects, _, clock, _ = make()
    coord.snooze(15 * 60)
    frame = run(coord, clock, BAD, 40)
    assert effects.delivered == [] and frame.snoozed
    assert snooze_label(coord.gate.snoozed_until).startswith("Snoozed until")
    coord.resume_notifications()
    assert not run(coord, clock, BAD, 1).snoozed and coord.snooze_status() == "Notifications: on"


def test_snooze_until_tomorrow_and_profile_are_saved():
    coord, _, _, _, saves = make()
    coord.snooze(None)
    assert coord.gate.snoozed_until is not None
    coord.set_profile("quiet")
    assert coord.gate.profile_name == "quiet" and coord.brain.profile.slouch_after == 60
    assert saves[-1]["notification_profile"] == "quiet"


def test_wake_from_sleep_reminder_goes_through_the_gate():
    coord, effects, _, clock, _ = make()
    coord.check_wake()
    assert effects.delivered == []
    clock.now += 3600  # the laptop slept for an hour
    coord.check_wake()
    assert effects.kinds() == ["info"] and "Welcome back" in effects.delivered[0][1]


def test_music_tick_and_shutdown_are_forwarded():
    coord, _, player, _, _ = make()
    coord.tick_music()
    coord.shutdown()
    assert player.ticks == 1 and player.stopped


# --- focus sessions ------------------------------------------------------------------------

def start_session(coord, effects):
    coord.update(GOOD)
    coord.start_focus()
    assert coord.focus.active


def test_starting_a_session_needs_calibration():
    coord, effects, _, _, _ = make()
    coord.update({"state": "uncalibrated", "calibrated": False})
    coord.start_focus()
    assert not coord.focus.active and effects.told == [CALIBRATE_FIRST]
    coord2, effects2, *_ = make()
    coord2.start_focus()  # nothing seen from the monitor yet
    assert not coord2.focus.active


def test_session_flows_from_focus_to_a_break_that_only_counts_while_away():
    coord, effects, _, clock, _ = make()
    start_session(coord, effects)
    assert "break" in effects.commands
    run(coord, clock, GOOD, 45 * 60 + 2)
    assert ("break", coord.focus.message("break_start"), True) in effects.delivered
    effects.delivered.clear()
    run(coord, clock, GOOD, 5 * 60)  # still at the desk: the break clock doesn't run
    assert coord.focus.break_remaining == 10 * 60 and "break_end" not in str(effects.delivered)
    effects.delivered.clear(); effects.commands.clear()
    run(coord, clock, AWAY, 10 * 60 + 15)
    assert ("break", "Break's over. Welcome back!", True) in effects.delivered
    assert "break" in effects.commands and not coord.focus.active


def test_posture_and_water_stay_quiet_during_a_break_and_the_plain_reminder_is_replaced():
    coord, effects, _, clock, _ = make()
    start_session(coord, effects)
    run(coord, clock, GOOD, 45 * 60 + 2)
    effects.delivered.clear()
    coord.water._present_seconds = 10_000  # water is due, but we're on a break
    run(coord, clock, BAD, 60)
    assert effects.delivered == []
    coord2, effects2, _, clock2, _ = make()
    start_session(coord2, effects2)
    effects2.delivered.clear()
    run(coord2, clock2, {**GOOD, "break_overdue": True}, 3)
    assert not any("Time for a break" in text for _, text, _ in effects2.delivered)


def test_timer_text_counts_down_or_up_and_can_be_hidden():
    coord, effects, _, clock, _ = make()
    assert coord.timer_text() == ""
    start_session(coord, effects)
    frame = run(coord, clock, GOOD, 12 * 60)
    assert frame.timer_text == "Focus 33:00"
    coord.set_timer_style("up")
    assert coord.update(GOOD).timer_text.startswith("Focus 12:0") and coord.timer_text().endswith("/ 45:00")
    coord.toggle_timer_display()
    assert coord.update(GOOD).timer_text == "" and coord.settings["timer_in_menubar"] is False
    assert "of 45:00" in coord.focus_status()  # the status text is still available


def test_break_timer_text():
    coord, effects, _, clock, _ = make()
    start_session(coord, effects)
    run(coord, clock, GOOD, 45 * 60 + 2)
    assert coord.timer_text() == "Break: step away"
    run(coord, clock, AWAY, 3 * 60)
    assert coord.timer_text().startswith("Break 7:") or coord.timer_text().startswith("Break 6:")
    coord.set_timer_style("up")
    assert "/ 10:00" in coord.timer_text()


def test_extend_stop_skip_and_auto_start():
    coord, effects, _, clock, saves = make()
    start_session(coord, effects)
    coord.extend_focus()
    assert coord.focus.focus_total == 50 * 60
    coord.stop_focus()
    assert not coord.focus.active
    coord.toggle_focus_auto()
    assert coord.focus.auto_start and saves[-1]["focus_auto_start"] is True
    start_session(coord, effects)
    run(coord, clock, GOOD, 45 * 60 + 2)
    coord.skip_break()
    assert coord.focus.state == "focus"  # auto-start began the next session


def test_lengths_presets_and_custom():
    coord, effects, _, clock, saves = make()
    coord.set_length("focus_minutes", 25)
    assert coord.settings["focus_minutes"] == 25 and saves[-1]["focus_minutes"] == 25
    start_session(coord, effects)
    assert coord.focus.focus_total == 25 * 60

    effects.minutes_answer = (True, 50)
    coord.custom_length("break_minutes")
    assert coord.settings["break_minutes"] == 50
    effects.minutes_answer = (True, 9999)
    coord.custom_length("break_minutes")
    assert coord.settings["break_minutes"] == 50 and "whole number" in effects.told[-1]
    effects.minutes_answer = (True, None)
    coord.custom_length("focus_minutes")
    assert coord.settings["focus_minutes"] == 25
    effects.minutes_answer = (False, None)  # cancelled
    told = len(effects.told)
    coord.custom_length("focus_minutes")
    assert len(effects.told) == told


# --- music -----------------------------------------------------------------------------------

def test_music_follows_the_session_and_the_music_switch():
    coord, effects, player, clock, _ = make(music_focus="jazz", music_break="rain")
    coord.update(GOOD)
    assert player.targets[-1] is None
    coord.start_focus()
    coord.update(GOOD)
    assert player.targets[-1] == "jazz"
    run(coord, clock, GOOD, 45 * 60 + 2)
    assert player.targets[-1] == "rain"
    coord.toggle_music()
    coord.update(GOOD)
    assert player.targets[-1] is None


def test_play_music_now_works_outside_a_session_and_a_session_takes_over():
    coord, effects, player, clock, _ = make(music_focus="piano")
    coord.toggle_music_preview()
    coord.update(GOOD)
    assert player.targets[-1] == "piano"
    coord.toggle_music_preview()
    coord.update(GOOD)
    assert player.targets[-1] is None
    coord.toggle_music_preview()
    coord.start_focus()
    coord.update(GOOD)
    assert coord.music_preview is False and player.targets[-1] == "piano"
    coord.toggle_music_preview()  # ignored while a session runs
    assert coord.music_preview is False


def test_music_choices_and_volume_are_saved():
    coord, _, player, _, saves = make()
    coord.set_music_choice("music_break", "piano")
    assert saves[-1]["music_break"] == "piano"
    coord.set_music_volume(0.6)
    assert player.volume == 0.6 and saves[-1]["music_volume"] == 0.6


def test_my_music_folder_flow(tmp_path):
    coord, effects, player, _, saves = make()
    coord.set_music_choice("music_focus", "folder")  # nothing chosen in the dialog
    assert coord.settings["music_focus"] != "folder"

    effects.folder_answer = str(tmp_path)  # a folder without songs
    coord.set_music_choice("music_focus", "folder")
    assert coord.settings["music_focus"] != "folder" and "couldn't find any songs" in effects.told[-1]

    (tmp_path / "a.wav").write_bytes(b"x")
    coord.set_music_choice("music_focus", "folder")
    assert coord.settings["music_focus"] == "folder" and coord.settings["music_folder"] == str(tmp_path)
    assert player.folder == str(tmp_path) and "Found 1 song" in effects.told[-1]


# --- water -----------------------------------------------------------------------------------

def test_water_reminder_fires_after_the_interval_at_the_desk_only():
    coord, effects, _, clock, _ = make(water_interval_minutes=30)
    run(coord, clock, GOOD, 30 * 60 - 5)
    assert effects.of("water") == []
    run(coord, clock, GOOD, 10)
    assert len(effects.of("water")) == 1 and "water" in effects.of("water")[0][1].lower()
    run(coord, clock, GOOD, 60)
    assert len(effects.of("water")) == 1  # not again until the next interval

    coord2, effects2, _, clock2, _ = make(water_interval_minutes=30)
    run(coord2, clock2, AWAY, 60 * 60)
    assert effects2.of("water") == []


def test_water_waits_through_a_snooze_then_fires():
    coord, effects, _, clock, _ = make(water_interval_minutes=30)
    coord.snooze(3600)
    run(coord, clock, GOOD, 40 * 60)
    assert effects.delivered == []
    clock.now += 3600  # the snooze is over
    run(coord, clock, GOOD, 4 * 60)  # (another message may take the first slot; the spacing rule then applies)
    assert len(effects.of("water")) == 1


def test_drinking_counts_a_glass_and_settings_are_saved():
    coord, _, _, clock, saves = make(water_interval_minutes=30)
    run(coord, clock, GOOD, 29 * 60)
    coord.drank_water()
    assert coord.glasses_today() == 1 and "1 glass today" in coord.water_status()
    assert saves[-1]["water_today"]["count"] == 1
    coord.toggle_water()
    assert coord.settings["water_enabled"] is False and "reminders off" in coord.water_status()
    coord.set_water_interval(90)
    assert coord.water.interval == 90 * 60 and saves[-1]["water_interval_minutes"] == 90


# --- nail biting -----------------------------------------------------------------------------

def test_toggling_nail_watch_saves_tells_the_monitor_and_explains_once():
    coord, effects, _, _, saves = make()
    coord.toggle_nails()
    assert coord.settings["nails_enabled"] and effects.told == [NAIL_INTRO]
    assert effects.commands == ["reload_settings"] and saves[-1]["nails_enabled"] is True
    coord.toggle_nails(); coord.toggle_nails()
    assert effects.told == [NAIL_INTRO] and effects.commands.count("reload_settings") == 3
    coord.set_nails_habit("high")
    assert coord.settings["nails_habit"] == "high" and effects.commands.count("reload_settings") == 4


def test_a_new_nail_alert_is_delivered_with_a_chime_and_baselines_are_respected():
    coord, effects, _, clock, _ = make(nails_enabled=True)
    coord.update({**GOOD, "nail_alerts": 4})  # first status seen: just the baseline
    coord.update({**GOOD, "nail_alerts": 4})
    assert effects.delivered == []
    coord.update({**GOOD, "nail_alerts": 5})
    assert effects.kinds() == ["nails"] and effects.delivered[0][2] is True
    coord.update({**GOOD, "nail_alerts": 0})  # the monitor restarted: no false alert
    coord.update({**GOOD, "nail_alerts": 1})
    assert effects.kinds() == ["nails", "nails"]


def test_nail_alerts_are_ignored_when_off_snoozed_or_on_a_break():
    off, e1, *_ = make(nails_enabled=False)
    off.update({**GOOD, "nail_alerts": 0}); off.update({**GOOD, "nail_alerts": 1})
    assert e1.delivered == []

    snoozed, e2, *_ = make(nails_enabled=True)
    snoozed.update({**GOOD, "nail_alerts": 0}); snoozed.snooze(900); snoozed.update({**GOOD, "nail_alerts": 1})
    assert e2.delivered == []

    brk, e3, _, clock, _ = make(nails_enabled=True)
    start_session(brk, e3)
    run(brk, clock, GOOD, 45 * 60 + 2)
    e3.delivered.clear()
    brk.update({**GOOD, "nail_alerts": 0}); brk.update({**GOOD, "nail_alerts": 1})
    assert e3.delivered == []


def test_a_nail_alert_is_not_swallowed_by_a_notification_that_just_went_out():
    coord, effects, *_ = make(nails_enabled=True, notification_profile="quiet")
    assert coord.gate.allow("slouch")
    coord.update({**GOOD, "nail_alerts": 0})
    coord.update({**GOOD, "nail_alerts": 1})
    assert effects.kinds() == ["nails"]


def test_missing_nail_counter_is_ignored():
    coord, effects, *_ = make(nails_enabled=True)
    coord.update(None)
    coord.update(GOOD)
    assert effects.delivered == [] and coord._nail_seen is None
