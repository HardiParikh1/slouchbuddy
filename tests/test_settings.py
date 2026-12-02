from slouchbuddy import settings


def test_defaults_when_no_file(tmp_path):
    assert settings.load(str(tmp_path)) == settings.DEFAULTS


def test_save_then_load_round_trip(tmp_path):
    settings.save({"notification_profile": "quiet"}, str(tmp_path))
    assert settings.load(str(tmp_path))["notification_profile"] == "quiet"


def test_broken_file_gives_defaults(tmp_path):
    (tmp_path / "settings.json").write_text("{not json")
    assert settings.load(str(tmp_path)) == settings.DEFAULTS
    (tmp_path / "settings.json").write_text("[1, 2]")
    assert settings.load(str(tmp_path)) == settings.DEFAULTS


def test_new_defaults_fill_in_for_old_files(tmp_path):
    (tmp_path / "settings.json").write_text("{}")
    assert settings.load(str(tmp_path))["notification_profile"] == "normal"
