"""Background music for focus sessions and breaks.

`wanted_choice` decides what should be playing; `MusicController` makes it so (fading between
sounds, shuffling a music folder, rendering generated sounds on first use). The sound itself is
played by a small backend, so the controller is unit-tested with a fake one and a fake clock.

Playback goes through macOS's NSSound, which is separate from the alert chime (sounddevice), so a
chime never cuts the music off.
"""
import os
import random
import subprocess
import threading
import time

from slouchbuddy import music_gen
from slouchbuddy.focus_session import BREAK, FOCUS

CHOICES = (
    ("off", "Silence"),
    ("lofi", "Lo-fi chill"),
    ("jazz", "Soft jazz chords"),
    ("piano", "Gentle piano"),
    ("ambient", "Ambient pad"),
    ("rain", "Rain"),
    ("brown", "Brown noise"),
    ("folder", "My music folder"),
)
LABELS = dict(CHOICES)
GENERATED = set(music_gen.NAMES)
VOLUME_CHOICES = (0.2, 0.4, 0.6, 0.8)
DEFAULT_FOCUS, DEFAULT_BREAK, DEFAULT_VOLUME = "lofi", "rain", 0.4

AUDIO_EXTENSIONS = (".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff", ".caf", ".flac")
FADE_SECONDS = 3.0
MAX_TICK_SECONDS = 1.0  # a stalled app shouldn't make the fade jump


def choice_or(value, default):
    return value if value in LABELS else default


def volume_or(value, default=DEFAULT_VOLUME):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1 else default


def preview_choice(saved):
    """What "Play music now" plays: the focus sound (nothing if that is set to Silence)."""
    key = choice_or(saved.get("music_focus"), DEFAULT_FOCUS)
    return None if key == "off" else key


def wanted_choice(focus_state, saved):
    """Which sound should be playing now: the focus sound while focusing, the break sound during a
    break, nothing otherwise (or when music is switched off). None means silence."""
    if not saved.get("music_enabled", True):
        return None
    if focus_state == FOCUS:
        key = choice_or(saved.get("music_focus"), DEFAULT_FOCUS)
    elif focus_state == BREAK:
        key = choice_or(saved.get("music_break"), DEFAULT_BREAK)
    else:
        return None
    return None if key == "off" else key


def list_tracks(folder, extensions=AUDIO_EXTENSIONS):
    """Playable audio files in `folder` (and its subfolders), sorted. Empty if the folder is missing."""
    found = []
    if folder and os.path.isdir(folder):
        for root, _dirs, files in os.walk(folder):
            found += [os.path.join(root, f) for f in files
                      if f.lower().endswith(tuple(extensions)) and not f.startswith(".")]
    return sorted(found)


def choose_folder():
    """Ask for a folder with the standard macOS dialog. "" if cancelled."""
    script = 'POSIX path of (choose folder with prompt "Choose the folder with your music")'
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip().rstrip("/") if result.returncode == 0 else ""


class NSSoundBackend:
    """Plays files with macOS's NSSound (mp3, m4a, wav, aiff... anything macOS can play)."""

    extensions = AUDIO_EXTENSIONS

    def open(self, path, loop):
        from AppKit import NSSound

        sound = NSSound.alloc().initWithContentsOfFile_byReference_(path, True)
        if sound is None:
            return None
        sound.setLoops_(bool(loop))
        return _NSSoundHandle(sound)


class _NSSoundHandle:
    def __init__(self, sound):
        self._sound = sound

    def play(self):
        return bool(self._sound.play())

    def stop(self):
        self._sound.stop()

    def set_volume(self, volume):
        self._sound.setVolume_(max(0.0, min(1.0, volume)))

    def is_playing(self):
        return bool(self._sound.isPlaying())


class MusicController:
    def __init__(self, backend, cache_dir, volume=DEFAULT_VOLUME, folder="", clock=time.monotonic,
                 rng=None, generate=music_gen.ensure_track, threaded=True):
        self._backend = backend
        self._extensions = getattr(backend, "extensions", AUDIO_EXTENSIONS)  # what this player can decode
        self._cache_dir = cache_dir
        self._clock = clock
        self._rng = rng or random.Random()
        self._generate = generate
        self._threaded = threaded
        self.volume = volume
        self.folder = folder
        self.target = None  # what we want playing (a key from CHOICES) or None
        self._sound = None
        self._playing = None  # the key of the sound that is loaded
        self._level = 0.0  # fade factor, 0 (silent) .. 1
        self._last_tick = clock()
        self._queue = []
        self._ready = {}  # generated key -> path
        self._pending = set()
        self._failed = set()
        self._retry_at = 0.0  # don't hammer a folder with no songs / a sound still being made
        self._lock = threading.Lock()

    # --- settings -------------------------------------------------------------------------
    def set_target(self, key):
        self.target = key if key in LABELS and key != "off" else None

    def set_volume(self, volume):
        self.volume = volume_or(volume, self.volume)

    def set_folder(self, folder):
        self.folder = folder or ""
        self._queue = []

    # --- generated sounds ---------------------------------------------------------------
    def _generated_path(self, key):
        """Path of a generated sound if it is ready; starts rendering it otherwise (None)."""
        with self._lock:
            if key in self._ready:
                return self._ready[key]
            if key in self._failed or key in self._pending:
                return None
            self._pending.add(key)
        if self._threaded:
            threading.Thread(target=self._render, args=(key,), daemon=True).start()
        else:
            self._render(key)
        with self._lock:
            return self._ready.get(key)

    def _render(self, key):
        try:
            path = self._generate(key, self._cache_dir)
            with self._lock:
                self._ready[key] = path
        except Exception as e:  # never take the menu bar app down over a sound
            print(f"Could not make the {key} sound: {e}")
            with self._lock:
                self._failed.add(key)
        finally:
            with self._lock:
                self._pending.discard(key)

    # --- playback -----------------------------------------------------------------------
    def _open_next_folder_track(self):
        """Load and start the next playable track of the folder. False if there is none."""
        if not self._queue:
            self._queue = list_tracks(self.folder, self._extensions)
            self._rng.shuffle(self._queue)
        attempts = len(self._queue)
        for _ in range(attempts):
            path = self._queue.pop(0)
            self._queue.append(path)  # keep cycling
            sound = self._backend.open(path, loop=False)
            if sound is not None:
                sound.set_volume(self.volume * self._level)
                if not sound.play():
                    continue  # macOS refused to play this file: try the next one
                self._sound = sound
                return True
        self._queue = []
        return False

    def _start(self, key):
        if key == "folder":
            ok = self._open_next_folder_track()
        else:
            path = self._generated_path(key) if key in GENERATED else None
            sound = self._backend.open(path, loop=True) if path else None
            ok = sound is not None
            if ok:
                sound.set_volume(0.0)
                ok = bool(sound.play())
                self._sound = sound if ok else None
        if ok:
            self._playing, self._level = key, 0.0
        else:
            self._retry_at = self._clock() + (5.0 if key == "folder" else 0.5)

    def _stop_sound(self):
        if self._sound is not None:
            self._sound.stop()
        self._sound, self._playing, self._level = None, None, 0.0

    def tick(self):
        """Call often (about 10 times a second): moves the fade and keeps the music going."""
        now = self._clock()
        dt = min(max(now - self._last_tick, 0.0), MAX_TICK_SECONDS)
        self._last_tick = now

        if self._sound is not None and self._playing != self.target:
            self._level = max(0.0, self._level - dt / FADE_SECONDS)  # fade out, then switch
            if self._level <= 0:
                self._stop_sound()
        elif self._sound is None and self.target is not None:
            if now >= self._retry_at:
                self._start(self.target)
        elif self._sound is not None:
            self._level = min(1.0, self._level + dt / FADE_SECONDS)
            if self._playing == "folder" and not self._sound.is_playing():
                self._sound = None  # the song ended: on to the next one
                if not self._open_next_folder_track():
                    self._playing, self._level = None, 0.0

        if self._sound is not None:
            self._sound.set_volume(self.volume * self._level)

    def shutdown(self):
        self.target = None
        self._stop_sound()

    # --- display ------------------------------------------------------------------------
    def status_text(self):
        if self.target is None:
            return "♪ Music: off right now" if self._sound is None else "♪ Fading out…"
        label = LABELS[self.target]
        if self._sound is not None and self._playing == self.target:
            return f"♪ Playing: {label}"
        if self.target in GENERATED:
            if self.target in self._failed:
                return f"♪ {label}: couldn't be made"
            return f"♪ Preparing {label}…"
        return f"♪ {label}: no songs found" if not list_tracks(self.folder, self._extensions) else f"♪ {label}: starting…"
