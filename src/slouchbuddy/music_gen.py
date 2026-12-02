"""Background sounds made entirely in code (no recordings, so nothing to license).

Each sound is a seamless loop rendered once, cached as a small WAV in data/music/, and played by
music.py. Everything is deterministic (fixed random seeds), so a sound is always the same.

Seamlessness: noise is shaped in the frequency domain (periodic by construction), steady tones are
snapped to whole cycles per loop, and anything that rings past the end wraps around to the start.
"""
import os
import random
import wave

import numpy as np

SR = 32000
LOOP_SECONDS = 64
VERSION = 1  # bump when a sound changes so cached files are re-rendered
NAMES = ("lofi", "jazz", "piano", "ambient", "rain", "brown")
TARGET_RMS = 0.10  # same loudness for every sound; the player's volume does the rest
PEAK_LIMIT = 0.9

CHORD_SECONDS = 4
PATTERN_SECONDS = 16  # four chords


def _n(seconds):
    return int(round(seconds * SR))


def _midi(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _snap(freq, seconds):
    """Nudge a frequency to a whole number of cycles per loop (inaudibly) so it loops without a click."""
    return max(1, round(freq * seconds)) / seconds


def _add(out, start, sig):
    """Mix `sig` into `out` at `start`, wrapping past the end so the loop has no seam."""
    n = len(out)
    start %= n
    done = 0
    while done < len(sig):
        chunk = min(len(sig) - done, n - start)
        out[start:start + chunk] += sig[done:done + chunk]
        done += chunk
        start = 0


def _filter(x, gain):
    """Shape `x` in the frequency domain with gain(frequencies). Periodic, so loops stay seamless."""
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    return np.fft.irfft(spectrum * gain(freqs), len(x))


def _finish(x):
    """Level to the common loudness, never clipping."""
    rms = float(np.sqrt(np.mean(x ** 2)))
    if rms > 0:
        x = x * (TARGET_RMS / rms)
    peak = float(np.abs(x).max())
    if peak > PEAK_LIMIT:
        x = x * (PEAK_LIMIT / peak)
    return x


# --- instruments ---------------------------------------------------------------------------

def _attack(t, seconds=0.006):
    return 1 - np.exp(-t / seconds)


def _release(tone, seconds=0.08):
    fade = min(len(tone), _n(seconds))
    tone[-fade:] *= np.linspace(1, 0, fade)
    return tone


def _ep_note(freq, dur, vel=1.0, bright=1.0):
    """Soft electric piano: a mellow fundamental with a bell-like overtone that fades quickly."""
    t = np.arange(_n(dur)) / SR
    tone = (np.sin(2 * np.pi * freq * t)
            + 0.38 * bright * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.5)
            + 0.12 * bright * np.sin(2 * np.pi * 4 * freq * t) * np.exp(-t / 0.18))
    return _release(tone * np.exp(-t / 1.1) * _attack(t)) * vel


def _piano_note(freq, dur, vel=1.0):
    t = np.arange(_n(dur)) / SR
    tone = (np.sin(2 * np.pi * freq * t) * np.exp(-t / 1.6)
            + 0.45 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.9)
            + 0.20 * np.sin(2 * np.pi * 3 * freq * t) * np.exp(-t / 0.4)
            + 0.06 * np.sin(2 * np.pi * 5 * freq * t) * np.exp(-t / 0.15))
    return _release(tone * _attack(t, 0.003)) * vel


def _bass_note(freq, dur, vel=1.0):
    t = np.arange(_n(dur)) / SR
    tone = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 2 * freq * t)
    return _release(tone * np.exp(-t / 0.9) * _attack(t, 0.01)) * vel


def _kick(dur=0.3):
    t = np.arange(_n(dur)) / SR
    freq = 45 + 75 * np.exp(-t / 0.05)
    return np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t / 0.09)


def _noise_burst(rng, dur, tau):
    t = np.arange(_n(dur)) / SR
    return rng.standard_normal(len(t)) * np.exp(-t / tau)


# --- sounds ----------------------------------------------------------------------------------

# Dm9 - G13 - Cmaj9 - Am9, voiced close together so the chords glide from one to the next.
# (upper notes as MIDI numbers, bass note)
CHORDS = (
    ([53, 57, 60, 64], 38),
    ([53, 59, 62, 64], 43),
    ([52, 55, 59, 62], 36),
    ([52, 55, 59, 60], 45),
)


def _chord_loop(seconds, rng, lofi):
    out = np.zeros(_n(seconds))
    loops = max(1, int(seconds // PATTERN_SECONDS))
    for loop in range(loops):
        for index, (notes, bass) in enumerate(CHORDS):
            t0 = loop * PATTERN_SECONDS + index * CHORD_SECONDS
            for k, m in enumerate(notes):  # a slightly rolled chord
                _add(out, _n(t0 + k * 0.035), _ep_note(_midi(m), 5.0, vel=0.5))
            for k, m in enumerate(notes[1:]):  # a softer second hit
                _add(out, _n(t0 + 2.5 + k * 0.03), _ep_note(_midi(m), 3.0, vel=0.28))
            _add(out, _n(t0), _bass_note(_midi(bass), 3.0))
            _add(out, _n(t0 + 2), _bass_note(_midi(bass + 7), 1.8, vel=0.6))
            if loop >= 1:  # a few sparse melody notes after the first pass
                for _ in range(rng.choice((1, 2, 2, 3))):
                    when = t0 + rng.choice((0.5, 1.0, 1.5, 2.0, 3.0, 3.5))
                    _add(out, _n(when), _ep_note(_midi(rng.choice(notes) + 12), 3.5, vel=0.3, bright=1.2))
            if lofi:  # soft drums: kick on 1 and 3, a brushed tick on 2 and 4
                nrng = np.random.default_rng(index + 10 * loop)
                for beat in (0, 2):
                    _add(out, _n(t0 + beat), _kick() * 0.5)
                for beat in (1, 3):
                    _add(out, _n(t0 + beat), _noise_burst(nrng, 0.12, 0.03) * 0.07)
    return out


def _lofi_texture(x, seconds, rng):
    """Warm it up: roll off the highs, wobble the pitch like worn tape, add vinyl crackle."""
    x = _filter(x, lambda f: 1 / np.sqrt(1 + (f / 2600) ** 4))
    k = max(1, round(0.6 * seconds))  # whole wobble cycles per loop
    wobble = (0.0025 * SR / (2 * np.pi * (k / seconds))) * np.sin(2 * np.pi * k * np.arange(len(x)) / len(x))
    x = np.interp((np.arange(len(x)) + wobble) % len(x), np.arange(len(x)), x, period=len(x))
    nrng = np.random.default_rng(7)
    for _ in range(int(seconds * 9)):
        pop = nrng.standard_normal(_n(0.004)) * np.exp(-np.arange(_n(0.004)) / SR / 0.0009)
        _add(x, int(nrng.integers(0, len(x))), pop * float(nrng.uniform(0.01, 0.05)))
    hiss = _filter(nrng.standard_normal(len(x)), lambda f: (f / (f + 1500)) / np.sqrt(1 + (f / 6000) ** 2))
    return x + hiss * 0.004


def _piano(seconds, rng):
    out = np.zeros(_n(seconds))
    scale = [0, 2, 4, 7, 9]  # C major pentatonic: every note sounds right with every other
    t = 0.5
    while t < seconds:
        m = 60 + 12 * rng.choice((-1, 0, 0, 1)) + rng.choice(scale)
        _add(out, _n(t), _piano_note(_midi(m), 6.0, vel=rng.uniform(0.5, 1.0)))
        t += rng.uniform(1.6, 4.2)
    return out + 0.3 * np.roll(out, _n(0.55)) + 0.18 * np.roll(out, _n(1.1))  # a little room echo


def _ambient(seconds):
    t = np.arange(_n(seconds)) / SR
    out = np.zeros(len(t))
    voices = (65.41, 130.81, 196.0, 293.66, 329.63, 523.25)  # C, with a soft 5th, 9th and 3rd
    for i, f in enumerate(voices):
        for detune in (0.9985, 1.0015):
            freq = _snap(f * detune, seconds)
            lfo = _snap(0.05 + 0.03 * i, seconds)  # slow swelling, different for every voice
            amp = 0.65 + 0.35 * np.sin(2 * np.pi * lfo * t + i * 1.3)
            out += amp * np.sin(2 * np.pi * freq * t + i) / (1 + 0.5 * i)
    return out


def _rain(seconds):
    rng = np.random.default_rng(3)
    hiss = _filter(
        rng.standard_normal(_n(seconds)),
        lambda f: (f / np.sqrt(f ** 2 + 500 ** 2)) / np.sqrt(1 + (f / 7500) ** 2) / (f + 200) ** 0.15,
    )
    level = float(hiss.std()) * 5
    for _ in range(int(seconds * 28)):  # individual drops
        dur = _n(0.08)
        t = np.arange(dur) / SR
        drop = np.sin(2 * np.pi * float(rng.uniform(1800, 5500)) * t) * np.exp(-t / float(rng.uniform(0.004, 0.012)))
        _add(hiss, int(rng.integers(0, len(hiss))), drop * float(rng.uniform(0.02, 0.12)) * level)
    gust = 1 + 0.12 * np.sin(2 * np.pi * 3 * np.arange(len(hiss)) / len(hiss))
    return hiss * gust


def _brown(seconds):
    rng = np.random.default_rng(5)
    return _filter(rng.standard_normal(_n(seconds)),
                   lambda f: 1 / np.maximum(f, 20) / np.sqrt(1 + (f / 4000) ** 2))


def render(name, seconds=LOOP_SECONDS):
    """A seamless loop of `seconds` as a float array in [-1, 1] at SR Hz."""
    rng = random.Random(11)
    if name == "jazz":
        x = _chord_loop(seconds, rng, lofi=False)
    elif name == "lofi":
        x = _lofi_texture(_chord_loop(seconds, rng, lofi=True), seconds, rng)
    elif name == "piano":
        x = _piano(seconds, rng)
    elif name == "ambient":
        x = _ambient(seconds)
    elif name == "rain":
        x = _rain(seconds)
    elif name == "brown":
        x = _brown(seconds)
    else:
        raise ValueError(f"unknown sound: {name}")
    return _finish(x)


def write_wav(path, samples):
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2")
    tmp = path + ".tmp"
    with wave.open(tmp, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes(pcm.tobytes())
    os.replace(tmp, path)


def track_path(name, cache_dir):
    return os.path.join(cache_dir, f"{name}_v{VERSION}.wav")


def ensure_track(name, cache_dir, seconds=LOOP_SECONDS):
    """Path of the cached WAV for `name`, rendering it first if needed."""
    path = track_path(name, cache_dir)
    if not os.path.exists(path):
        os.makedirs(cache_dir, exist_ok=True)
        write_wav(path, render(name, seconds))
    return path
