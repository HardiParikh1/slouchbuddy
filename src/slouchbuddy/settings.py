"""Small JSON file of user preferences (data/settings.json)."""
import json
import os

from slouchbuddy import config

DEFAULTS = {
    "notification_profile": "normal",
    "water_enabled": True,
    "water_interval_minutes": 60,
    "water_today": {"date": "", "count": 0},
    "focus_minutes": 45,
    "break_minutes": 10,
    "focus_auto_start": False,  # start the next focus session right after a break
    "timer_style": "down",  # "down": time left, "up": time so far out of the total
    "nails_enabled": False,  # nail-biting watch (beta): off until you switch it on
    "nails_habit": "medium",  # how strong the habit is: "low", "medium" or "high" (how often to remind)
    "nails_intro_seen": False,  # the one-time "how this works / its limits" message was shown
    "timer_in_menubar": True,  # show the session timer next to the koala in the menu bar
    "music_enabled": True,  # background music during focus sessions and breaks
    "music_focus": "lofi",
    "music_break": "rain",
    "music_volume": 0.4,
    "music_folder": "",  # the folder behind the "My music folder" choice
}


def _path(base_dir=None):
    return os.path.join(base_dir or os.path.join(config.DATA_ROOT, "data"), "settings.json")


def load(base_dir=None):
    """Saved settings merged over the defaults; a missing or broken file gives the defaults."""
    try:
        with open(_path(base_dir)) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    return {**DEFAULTS, **saved}


def save(settings, base_dir=None):
    path = _path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(settings, f, indent=2)
    os.replace(tmp, path)
