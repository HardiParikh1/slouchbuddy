import os
import wave

import numpy as np
import pytest

from slouchbuddy import music_gen

SECONDS = 16  # one chord pattern: quick to render, same code paths as the 64 s loops


@pytest.mark.parametrize("name", music_gen.NAMES)
def test_every_sound_renders_a_clean_seamless_loop(name):
    x = music_gen.render(name, SECONDS)
    assert len(x) == SECONDS * music_gen.SR and np.isfinite(x).all()
    assert np.abs(x).max() <= music_gen.PEAK_LIMIT + 1e-9  # never clips
    assert 0.05 < np.sqrt(np.mean(x ** 2)) <= music_gen.TARGET_RMS + 1e-9  # audible, not blaring
    # Seamless: the jump where the loop wraps is no bigger than normal sample-to-sample movement.
    assert abs(x[0] - x[-1]) <= 3 * np.std(np.diff(x))


def test_rendering_is_deterministic_and_sounds_differ():
    a, b = music_gen.render("piano", SECONDS), music_gen.render("piano", SECONDS)
    assert np.array_equal(a, b)
    assert not np.allclose(music_gen.render("jazz", SECONDS), music_gen.render("lofi", SECONDS))


def test_unknown_sound_is_an_error():
    with pytest.raises(ValueError):
        music_gen.render("polka")


def test_wav_round_trip_and_caching(tmp_path):
    path = music_gen.ensure_track("brown", str(tmp_path), seconds=2)
    with wave.open(path) as f:
        assert (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, music_gen.SR)
        assert f.getnframes() == 2 * music_gen.SR
    mtime = os.path.getmtime(path)
    assert music_gen.ensure_track("brown", str(tmp_path), seconds=2) == path
    assert os.path.getmtime(path) == mtime  # not rendered again
    assert not [p for p in os.listdir(tmp_path) if p.endswith(".tmp")]
