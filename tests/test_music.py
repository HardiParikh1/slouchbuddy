import os
import random

from slouchbuddy import music
from slouchbuddy.music import MusicController, list_tracks, wanted_choice


class FakeSound:
    def __init__(self, path, loop):
        self.path, self.loop = path, loop
        self.volume, self.playing, self.stopped = None, False, False

    def play(self):
        self.playing = True
        return True

    def stop(self):
        self.playing, self.stopped = False, True

    def set_volume(self, v):
        self.volume = v

    def is_playing(self):
        return self.playing


class FakeBackend:
    def __init__(self, unplayable=()):
        self.opened, self.unplayable = [], set(unplayable)

    def open(self, path, loop):
        if path in self.unplayable:
            return None
        sound = FakeSound(path, loop)
        self.opened.append(sound)
        return sound


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def make(tmp_path, backend=None, generate=None, **kw):
    clock = Clock()
    backend = backend or FakeBackend()
    generate = generate or (lambda key, cache: f"/cache/{key}.wav")
    ctl = MusicController(backend, str(tmp_path), clock=clock, rng=random.Random(1), generate=generate,
                          threaded=False, **kw)
    return ctl, backend, clock


def run(ctl, clock, seconds, step=0.1):
    for _ in range(int(round(seconds / step))):
        clock.now += step
        ctl.tick()


def test_wanted_choice_follows_the_session_state():
    saved = {"music_enabled": True, "music_focus": "jazz", "music_break": "rain"}
    assert wanted_choice("focus", saved) == "jazz"
    assert wanted_choice("break", saved) == "rain"
    assert wanted_choice("idle", saved) is None
    assert wanted_choice("focus", {**saved, "music_enabled": False}) is None
    assert wanted_choice("focus", {**saved, "music_focus": "off"}) is None
    assert wanted_choice("focus", {"music_focus": "nonsense"}) == music.DEFAULT_FOCUS  # bad saved value


def test_starts_silent_then_fades_in_to_the_chosen_volume(tmp_path):
    ctl, backend, clock = make(tmp_path, volume=0.5)
    ctl.set_target("rain")
    run(ctl, clock, 0.3)
    sound = backend.opened[0]
    assert sound.path == "/cache/rain.wav" and sound.loop and sound.playing
    assert sound.volume < 0.1  # still fading in
    run(ctl, clock, music.FADE_SECONDS + 0.5)
    assert abs(sound.volume - 0.5) < 1e-6


def test_volume_changes_apply_live(tmp_path):
    ctl, backend, clock = make(tmp_path, volume=0.2)
    ctl.set_target("rain")
    run(ctl, clock, 5)
    ctl.set_volume(0.8)
    run(ctl, clock, 0.2)
    assert abs(backend.opened[0].volume - 0.8) < 1e-6


def test_switching_fades_out_the_old_sound_before_the_new_one(tmp_path):
    ctl, backend, clock = make(tmp_path)
    ctl.set_target("jazz")
    run(ctl, clock, 5)
    ctl.set_target("rain")
    run(ctl, clock, 1)
    assert len(backend.opened) == 1 and not backend.opened[0].stopped  # still fading out
    run(ctl, clock, 4)
    assert backend.opened[0].stopped
    assert backend.opened[-1].path == "/cache/rain.wav" and backend.opened[-1].playing


def test_no_target_fades_out_and_stops(tmp_path):
    ctl, backend, clock = make(tmp_path)
    ctl.set_target("brown")
    run(ctl, clock, 5)
    ctl.set_target(None)
    run(ctl, clock, 4)
    assert backend.opened[0].stopped and "off" in ctl.status_text()


def test_a_sound_that_is_still_rendering_starts_when_ready(tmp_path):
    ready = []
    ctl, backend, clock = make(tmp_path, generate=lambda key, cache: ready.append(key) or f"/cache/{key}.wav")
    ctl._threaded = True
    ctl._generated_path = lambda key: f"/cache/{key}.wav" if ready else None  # not made yet
    ctl.set_target("lofi")
    run(ctl, clock, 1)
    assert backend.opened == []
    ready.append("lofi")
    run(ctl, clock, 1)
    assert backend.opened and backend.opened[0].playing


def test_failed_generation_is_reported_and_does_not_crash(tmp_path, capsys):
    def boom(key, cache):
        raise RuntimeError("no disk")

    ctl, backend, clock = make(tmp_path, generate=boom)
    ctl.set_target("piano")
    run(ctl, clock, 3)
    assert backend.opened == [] and "couldn't be made" in ctl.status_text()


def test_a_sound_macos_refuses_to_play_is_not_treated_as_playing(tmp_path):
    class Refuses(FakeBackend):
        def open(self, path, loop):
            sound = super().open(path, loop)
            sound.play = lambda: False
            return sound

    ctl, backend, clock = make(tmp_path, backend=Refuses())
    ctl.set_target("rain")
    run(ctl, clock, 2)
    assert "Playing" not in ctl.status_text()


def test_status_text(tmp_path):
    ctl, backend, clock = make(tmp_path)
    ctl.set_target("lofi")
    run(ctl, clock, 1)
    assert ctl.status_text() == "♪ Playing: Lo-fi chill"


# --- the user's own folder ---------------------------------------------------------------

def make_folder(tmp_path, names):
    for n in names:
        (tmp_path / n).write_bytes(b"x")
    return str(tmp_path)


def test_list_tracks_keeps_audio_only(tmp_path):
    folder = make_folder(tmp_path, ["a.mp3", "b.M4A", "notes.txt", ".hidden.mp3", "c.wav"])
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "d.flac").write_bytes(b"x")
    names = [os.path.relpath(p, folder).replace(os.sep, "/") for p in list_tracks(folder)]
    assert names == ["a.mp3", "b.M4A", "c.wav", "sub/d.flac"]
    assert list_tracks("/definitely/not/here") == [] and list_tracks("") == []


def test_folder_plays_songs_one_after_another_without_repeating_until_all_played(tmp_path):
    folder = make_folder(tmp_path, ["a.mp3", "b.mp3", "c.mp3"])
    ctl, backend, clock = make(tmp_path / "cache", folder=folder)
    ctl.set_target("folder")
    run(ctl, clock, 1)
    played = [backend.opened[0].path]
    for _ in range(2):
        backend.opened[-1].playing = False  # the song ends
        run(ctl, clock, 0.3)
        played.append(backend.opened[-1].path)
    assert sorted(played) == sorted(list_tracks(folder)) and not backend.opened[0].loop


def test_folder_skips_unplayable_files_and_copes_with_no_songs(tmp_path):
    folder = make_folder(tmp_path, ["bad.mp3", "good.mp3"])
    ctl, backend, clock = make(tmp_path / "cache", backend=FakeBackend(unplayable=[folder + "/bad.mp3"]), folder=folder)
    ctl.set_target("folder")
    run(ctl, clock, 1)
    assert backend.opened[0].path.endswith("good.mp3")

    empty, backend2, clock2 = make(tmp_path / "cache2", folder=str(tmp_path / "nothing"))
    empty.set_target("folder")
    run(empty, clock2, 30)
    assert backend2.opened == [] and "no songs found" in empty.status_text()
