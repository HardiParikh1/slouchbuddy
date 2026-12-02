import subprocess
from types import SimpleNamespace

from slouchbuddy import dialogs


def fake_run(stdout="", returncode=0, captured=None):
    def run(cmd, **kw):
        if captured is not None:
            captured.append(cmd)
        return SimpleNamespace(stdout=stdout, returncode=returncode)
    return run


def test_ask_minutes_parses_a_number(monkeypatch):
    monkeypatch.setattr(dialogs.subprocess, "run", fake_run("50\n"))
    assert dialogs.ask_minutes("How long?", 45) == (True, 50)


def test_ask_minutes_distinguishes_cancel_from_typing_text(monkeypatch):
    monkeypatch.setattr(dialogs.subprocess, "run", fake_run("", returncode=1))
    assert dialogs.ask_minutes("How long?", 45) == (False, None)
    monkeypatch.setattr(dialogs.subprocess, "run", fake_run("an hour"))
    assert dialogs.ask_minutes("How long?", 45) == (True, None)


def test_ask_text_quotes_the_prompt_and_survives_a_missing_osascript(monkeypatch):
    seen = []
    monkeypatch.setattr(dialogs.subprocess, "run", fake_run("x", captured=seen))
    dialogs.ask_text('Say "hi"', default='a"b')
    script = seen[0][2]
    assert 'Say \\"hi\\"' in script and 'default answer "a\\"b"' in script

    def boom(*a, **k):
        raise FileNotFoundError

    monkeypatch.setattr(dialogs.subprocess, "run", boom)
    assert dialogs.ask_text("x") is None
