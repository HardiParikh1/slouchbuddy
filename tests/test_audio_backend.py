import sys
import wave

import numpy as np
import pytest

from slouchbuddy import audio_backend as ab
from slouchbuddy import music, music_gen


def write_pcm(path, samples, width=2, channels=1, rate=8000):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(width)
        f.setframerate(rate)
        f.writeframes(samples)


class ListReader:
    """A tiny in-memory reader standing in for a file."""
    channels, samplerate = 1, 8000

    def __init__(self, data):
        self.data = np.asarray(data, dtype=np.float32).reshape(-1, 1)
        self.pos = 0
        self.closed = False

    def read(self, frames):
        block = self.data[self.pos:self.pos + frames]
        self.pos += len(block)
        return block

    def rewind(self):
        self.pos = 0

    def close(self):
        self.closed = True


# --- WAV decoding ------------------------------------------------------------------------

def test_wav_reader_reads_16_bit_in_blocks_and_rewinds(tmp_path):
    samples = (np.array([0, 16384, -16384, 32767]) ).astype("<i2")
    path = tmp_path / "a.wav"
    write_pcm(path, samples.tobytes())
    r = ab.WavReader(str(path))
    assert (r.channels, r.samplerate) == (1, 8000)
    first, second = r.read(2), r.read(10)
    assert first.shape == (2, 1) and second.shape == (2, 1)
    assert np.allclose(np.vstack([first, second])[:, 0], [0, 0.5, -0.5, 32767 / 32768])
    assert r.read(5).shape == (0, 1)  # the end
    r.rewind()
    assert r.read(1)[0, 0] == 0
    r.close()


def test_wav_reader_handles_8_bit_24_bit_and_32_bit(tmp_path):
    p8 = tmp_path / "8.wav"
    write_pcm(p8, bytes([128, 255, 0]), width=1)
    assert np.allclose(ab.WavReader(str(p8)).read(3)[:, 0], [0, 127 / 128, -1])

    p24 = tmp_path / "24.wav"
    write_pcm(p24, b"".join(v.to_bytes(3, "little", signed=True) for v in (0, 4194304, -4194304)), width=3)
    assert np.allclose(ab.WavReader(str(p24)).read(3)[:, 0], [0, 0.5, -0.5])

    p32 = tmp_path / "32.wav"
    write_pcm(p32, np.array([0, 1 << 30, -(1 << 30)], dtype="<i4").tobytes(), width=4)
    assert np.allclose(ab.WavReader(str(p32)).read(3)[:, 0], [0, 0.5, -0.5])


def test_stereo_is_kept_and_surround_is_mixed_down_to_two_channels(tmp_path):
    stereo = tmp_path / "s.wav"
    write_pcm(stereo, np.array([1000, -1000, 2000, -2000], dtype="<i2").tobytes(), channels=2)
    r = ab.WavReader(str(stereo))
    assert r.channels == 2 and r.read(2).shape == (2, 2)

    surround = tmp_path / "6.wav"
    write_pcm(surround, np.arange(12, dtype="<i2").tobytes(), channels=6)
    r = ab.WavReader(str(surround))
    assert r.channels == 2 and r.read(2).shape == (2, 2)


def test_a_generated_sound_round_trips_through_the_reader(tmp_path):
    path = tmp_path / "g.wav"
    original = music_gen.render("brown", 2)
    music_gen.write_wav(str(path), original)
    r = ab.WavReader(str(path))
    assert r.samplerate == music_gen.SR
    got = np.vstack([r.read(10_000), r.read(100_000)])[:, 0]
    assert len(got) == len(original) and np.allclose(got, original, atol=1e-3)


def test_open_reader_returns_none_for_what_it_cannot_play(tmp_path, monkeypatch):
    monkeypatch.setattr(ab, "sf", None)  # as if libsndfile isn't installed
    (tmp_path / "x.mp3").write_bytes(b"x")
    (tmp_path / "bad.wav").write_bytes(b"not a wav file")
    assert ab.open_reader(str(tmp_path / "x.mp3")) is None
    assert ab.open_reader(str(tmp_path / "bad.wav")) is None
    assert ab.open_reader(str(tmp_path / "missing.wav")) is None
    good = tmp_path / "ok.wav"
    write_pcm(good, np.zeros(10, dtype="<i2").tobytes())
    assert isinstance(ab.open_reader(str(good)), ab.WavReader)


def test_supported_extensions_without_soundfile_is_wav_only(monkeypatch):
    monkeypatch.setattr(ab, "sf", None)
    assert ab.supported_extensions() == (".wav",)
    assert ab.SoundDeviceBackend().extensions == (".wav",)


def test_supported_extensions_follow_what_libsndfile_can_read(monkeypatch):
    class FakeSf:
        @staticmethod
        def available_formats():
            return {"WAV": "", "FLAC": "", "MP3": ""}

    monkeypatch.setattr(ab, "sf", FakeSf)
    assert ab.supported_extensions() == (".wav", ".flac", ".mp3")


# --- the audio-thread callback ---------------------------------------------------------------

def run_callback(handle, frames):
    out = np.ones((frames, 1), dtype=np.float32)
    try:
        handle._callback(out, frames, None, None)
        stopped = False
    except ab.CallbackStop:
        stopped = True
    return out[:, 0], stopped


def test_callback_applies_the_volume():
    h = ab._Handle(ListReader([1.0] * 8), loop=True)
    h.set_volume(0.25)
    out, stopped = run_callback(h, 4)
    assert np.allclose(out, 0.25) and not stopped


def test_looping_wraps_around_without_a_gap():
    h = ab._Handle(ListReader([1, 2, 3]), loop=True)
    h.set_volume(1.0)
    out, stopped = run_callback(h, 8)
    assert list(out) == [1, 2, 3, 1, 2, 3, 1, 2] and not stopped


def test_a_song_that_ends_is_zero_filled_and_stops_the_stream():
    h = ab._Handle(ListReader([1, 1, 1]), loop=False)
    h.set_volume(1.0)
    out, stopped = run_callback(h, 5)
    assert list(out) == [1, 1, 1, 0, 0] and stopped


def test_an_empty_looping_file_does_not_hang():
    h = ab._Handle(ListReader([]), loop=True)
    out, stopped = run_callback(h, 4)
    assert stopped and list(out) == [0, 0, 0, 0]


def test_volume_is_clamped_and_stop_closes_the_file():
    reader = ListReader([1.0])
    h = ab._Handle(reader, loop=True)
    h.set_volume(7)
    assert h._volume == 1.0
    h.set_volume(-1)
    assert h._volume == 0.0
    assert not h.is_playing()
    h.stop()
    assert reader.closed and not h.is_playing()


def test_without_sounddevice_nothing_plays_and_nothing_crashes(monkeypatch, tmp_path):
    monkeypatch.setattr(ab, "sd", None)
    path = tmp_path / "a.wav"
    write_pcm(path, np.zeros(10, dtype="<i2").tobytes())
    assert ab.SoundDeviceBackend().open(str(path), loop=True) is None
    assert ab._Handle(ListReader([1.0]), loop=True).play() is False


def test_play_reports_failure_when_there_is_no_audio_device(monkeypatch):
    class BrokenSd:
        CallbackStop = ab.CallbackStop

        class OutputStream:
            def __init__(self, **kw):
                raise OSError("no device")

    monkeypatch.setattr(ab, "sd", BrokenSd)
    h = ab._Handle(ListReader([1.0]), loop=True)
    assert h.play() is False and not h.is_playing()


# --- choosing a backend; the controller respects what the backend can play -------------------------

def test_default_backend_per_platform(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(ab.default_backend(), music.NSSoundBackend)
    for platform in ("win32", "linux"):
        monkeypatch.setattr(sys, "platform", platform)
        assert isinstance(ab.default_backend(), ab.SoundDeviceBackend)


def test_the_controller_only_lists_songs_the_backend_can_decode(tmp_path):
    class WavOnly:
        extensions = (".wav",)

        def open(self, path, loop):
            return None

    (tmp_path / "song.mp3").write_bytes(b"x")
    ctl = music.MusicController(WavOnly(), str(tmp_path / "cache"), folder=str(tmp_path), threaded=False)
    ctl.set_target("folder")
    ctl.tick()
    assert "no songs found" in ctl.status_text()
    (tmp_path / "song.wav").write_bytes(b"x")
    assert "no songs found" not in ctl.status_text()
