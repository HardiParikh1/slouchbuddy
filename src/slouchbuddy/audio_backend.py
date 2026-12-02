"""Music playback for Windows and Linux (macOS uses NSSound; see music.NSSoundBackend).

`SoundDeviceBackend` has the same small interface as the macOS backend: `open(path, loop)` returns
a handle with play / stop / set_volume / is_playing, or None if the file can't be played. Songs
are streamed from disk in small blocks, so even a long track uses almost no memory.

Both libraries are optional at import time (like the alert sound): without `sounddevice` nothing
plays, and without `soundfile` only WAV files (which includes every generated sound) can be played.
"""
import sys
import wave

import numpy as np

try:
    import sounddevice as sd
except (ImportError, OSError):  # package or PortAudio missing (e.g. headless Linux)
    sd = None
try:
    import soundfile as sf
except (ImportError, OSError):  # package or libsndfile missing
    sf = None

CallbackStop = sd.CallbackStop if sd is not None else type("CallbackStop", (Exception,), {})

MAX_CHANNELS = 2  # more than stereo is mixed down to its first two channels


class WavReader:
    """Reads a PCM WAV with the standard library (8, 16, 24 and 32-bit)."""

    def __init__(self, path):
        self._file = wave.open(path, "rb")
        self._width = self._file.getsampwidth()
        self._file_channels = self._file.getnchannels()
        if self._width not in (1, 2, 3, 4):
            self._file.close()
            raise ValueError("unsupported WAV sample size")
        self.channels = min(MAX_CHANNELS, self._file_channels)
        self.samplerate = self._file.getframerate()

    def read(self, frames):
        raw = self._file.readframes(frames)
        if not raw:
            return np.zeros((0, self.channels), dtype=np.float32)
        if self._width == 1:
            data = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
        elif self._width == 2:
            data = np.frombuffer(raw, "<i2").astype(np.float32) / 32768.0
        elif self._width == 3:
            b = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
            ints = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
            ints = np.where(ints & 0x800000, ints - 0x1000000, ints)
            data = ints.astype(np.float32) / 8388608.0
        else:
            data = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648.0
        return data.reshape(-1, self._file_channels)[:, :self.channels]

    def rewind(self):
        self._file.rewind()

    def close(self):
        self._file.close()


class SoundFileReader:
    """Reads anything libsndfile knows (flac, ogg, mp3, aiff, float WAV...)."""

    def __init__(self, path):
        self._file = sf.SoundFile(path)
        self.channels = min(MAX_CHANNELS, self._file.channels)
        self.samplerate = self._file.samplerate

    def read(self, frames):
        return self._file.read(frames, dtype="float32", always_2d=True)[:, :self.channels]

    def rewind(self):
        self._file.seek(0)

    def close(self):
        self._file.close()


def open_reader(path):
    """A reader for `path`, or None if it can't be decoded here."""
    if str(path).lower().endswith(".wav"):
        try:
            return WavReader(path)
        except (wave.Error, EOFError, OSError, ValueError):
            pass  # e.g. a float WAV: let libsndfile try
    if sf is None:
        return None
    try:
        return SoundFileReader(path)
    except Exception:  # unreadable, unsupported or corrupt file
        return None


def supported_extensions():
    extensions = [".wav"]
    if sf is not None:
        formats = sf.available_formats()
        for ext, fmt in ((".flac", "FLAC"), (".ogg", "OGG"), (".oga", "OGG"), (".aif", "AIFF"),
                         (".aiff", "AIFF"), (".mp3", "MP3")):
            if fmt in formats:
                extensions.append(ext)
    return tuple(extensions)


class _Handle:
    def __init__(self, reader, loop):
        self._reader = reader
        self._loop = loop
        self._volume = 0.0
        self._stream = None
        self._finished = False

    def _fill(self, frames):
        block = self._reader.read(frames)
        if self._loop:
            while len(block) < frames:
                self._reader.rewind()
                more = self._reader.read(frames - len(block))
                if not len(more):
                    break  # an empty file: don't spin forever
                block = np.concatenate([block, more])
        return block

    def _callback(self, outdata, frames, time_info, status):
        """Runs on the audio thread: fill the next block, or finish the song."""
        block = self._fill(frames)
        n = len(block)
        outdata[:n] = block * self._volume
        if n < frames:
            outdata[n:] = 0
            raise CallbackStop

    def _on_finished(self):
        self._finished = True

    def play(self):
        if sd is None:
            return False
        try:
            extra = None
            if sys.platform == "win32" and hasattr(sd, "WasapiSettings"):
                extra = sd.WasapiSettings(auto_convert=True)  # let Windows convert the sample rate
            self._stream = sd.OutputStream(
                samplerate=self._reader.samplerate, channels=self._reader.channels, dtype="float32",
                callback=self._callback, finished_callback=self._on_finished, extra_settings=extra,
            )
            self._stream.start()
            return True
        except Exception as e:  # no audio device, device busy, format refused...
            print(f"Music playback failed: {e}")
            self._stream = None
            return False

    def stop(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        self._finished = True
        try:
            self._reader.close()
        except Exception:
            pass

    def set_volume(self, volume):
        self._volume = max(0.0, min(1.0, float(volume)))

    def is_playing(self):
        return self._stream is not None and not self._finished and bool(self._stream.active)


class SoundDeviceBackend:
    """Plays files through the default output device with sounddevice."""

    @property
    def extensions(self):
        return supported_extensions()

    def open(self, path, loop):
        if sd is None:
            return None
        reader = open_reader(path)
        return _Handle(reader, loop) if reader is not None else None


def default_backend():
    """The right player for this OS."""
    if sys.platform == "darwin":
        from slouchbuddy.music import NSSoundBackend

        return NSSoundBackend()
    return SoundDeviceBackend()
