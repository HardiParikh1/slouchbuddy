"""Tiny native macOS dialogs (through osascript), kept separate so they are easy to fake in tests."""
import subprocess


def _quote(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def ask_text(prompt, default=""):
    """Ask for a line of text. None if the dialog was cancelled."""
    script = (f'text returned of (display dialog "{_quote(prompt)}" default answer "{_quote(str(default))}" '
              'buttons {"Cancel", "OK"} default button "OK")')
    try:
        result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def ask_minutes(prompt, default):
    """Ask for a whole number of minutes. Returns (ok, value): ok False means cancelled, and
    value None with ok True means the answer wasn't a whole number."""
    text = ask_text(prompt, default)
    if text is None:
        return False, None
    try:
        return True, int(text)
    except ValueError:
        return True, None
