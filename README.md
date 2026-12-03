# Slouchbuddy 🐨

[![CI](https://github.com/HardiParikh1/slouchbuddy/actions/workflows/ci.yml/badge.svg)](https://github.com/HardiParikh1/slouchbuddy/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/slouchbuddy)](https://pypi.org/project/slouchbuddy/)

**Your slouch-fixing desk buddy.** A real-time posture coach for people who work from home: it watches you through your webcam, learns what *your* good posture looks like, and an animated koala in your menu bar nudges you (kindly) when you've been slouching for too long.

![The Slouchbuddy dashboard](https://raw.githubusercontent.com/HardiParikh1/slouchbuddy/main/docs/dashboard.png)

## Why I built this

After about six months of working from home, my posture was wrecked. No office chair, no colleagues walking past, just me, a laptop and hours of slowly sinking into the desk. I knew I should sit up straight, but nothing was reminding me, and by the time I noticed, I'd been hunched over for an hour.

Posture apps I looked at either wanted a wearable or only gave a generic "sit up" timer. I figured the better fix was to build the thing I actually wanted: a live monitor that sees how I'm sitting right now, compares it to my own upright baseline, and taps me on the shoulder only when it matters.

It started as a webcam experiment and grew into a small menu bar app, an analytics dashboard so I can see whether I'm actually improving, and a koala that hangs out in my menu bar so that working alone is a little less lonely (and the nagging is a lot friendlier).

## Features

- **Real-time pose tracking** (MediaPipe) with a live camera view you can open when you want it
- **Per-user calibration:** your upright pose is the baseline, so it adapts to your camera angle and body proportions
- **Five posture checks:** uneven shoulders, head forward, head tilt and leaning toward the screen (all relative to your baseline), plus an **absolute** check for head level with or below the shoulders that ignores calibration
- **A 0-100 posture score,** weighted across those checks
- **A koala buddy** that reacts to how you sit (happy, lazy-slouching, oops, curious, sleepy, coffee break). On macOS it lives in the menu bar; anything it has to say arrives as a notification: specific tips ("shoulders are uneven", "chin back"), an occasional cheer after a recovery, good-streak milestones and break reminders
- **Gentle alerts:** only after posture stays bad for a sustained period, spaced out by one notification gatekeeper (**Quiet / Normal / Strict**), a soft chime (configurable) and no nagging, plus **snooze** (15 min, 30 min, 1 hour or until tomorrow) with a little "Zzz" on the koala
- **Focus sessions:** choose your focus and break lengths (45 + 10 by default), with a count-down or count-up timer you can show in the menu bar. The break only counts while the camera sees an **empty chair**, so you really do step away
- **Background music:** lo-fi, soft jazz chords, gentle piano, an ambient pad, rain or brown noise, all generated in code (nothing to download or license), or shuffle your own music folder, with separate sounds for focus and for breaks
- **Water reminders** that only count the time you're at your desk, with a daily glass counter
- **Nail-biting watch** (beta, opt-in): notices fingers staying at your mouth and nudges you, as often as your habit needs
- **Break reminders** and a friendly "sit up" notification whenever your laptop wakes from sleep
- **A cosy analytics dashboard** (Streamlit + Plotly) with day / week / month / year views, good-vs-bad percentages and your most frequent issues
- **Starts at login** on macOS, Windows and Linux
- **Private by design:** everything runs locally; no video or data leaves your machine, and pausing releases the camera entirely

## Install

Requires Python 3.9-3.12 and a webcam.

```bash
pip install slouchbuddy
```

Or straight from GitHub: `pip install git+https://github.com/HardiParikh1/slouchbuddy.git`. From a clone: `pip install .`, or `pip install -e ".[dev]"` for development.

## Usage

```bash
slouchbuddy              # macOS: koala in the menu bar. Windows/Linux: the koala card
slouchbuddy dashboard    # analytics dashboard in your browser
slouchbuddy run          # plain camera window (C = calibrate, B = break taken, Q = quit)
slouchbuddy buddy        # the on-screen koala card (Windows/Linux)
slouchbuddy menubar      # the menu bar koala (macOS)
slouchbuddy test-sound   # hear the alert sound
slouchbuddy install-login / uninstall-login
```

**First run:** sit up straight as you would at your desk, then choose **Calibrate** from the koala's menu. If the wrong camera opens (e.g. an iPhone through Continuity Camera), set `CAMERA_INDEX=1` (or 2, ...), or use `slouchbuddy install-login --camera 1` for the login item.

### The koala buddy

On macOS the koala lives **only in the menu bar**, animated next to your live score and changing mood with your posture. Nothing is drawn over your screen. Click it to calibrate, take a break, pause (which turns the camera off), open the camera view or open the dashboard, or open the submenus below.

On Windows and Linux there's no menu bar koala, so `slouchbuddy` opens a small koala card in the top-right corner of your screen instead (drag it anywhere, right-click for the same menu, including every option in [Menu features](#menu-features)).

Its behaviour is explained in [How it works](docs/ARCHITECTURE.md).

### Menu features

Everything here lives in the koala's menu (the menu bar on macOS, a right-click on the card on Windows and Linux), and your choices are remembered between runs. The menus are the same everywhere; the few differences are noted below.

**Notifications.** Every message goes through one gatekeeper that spaces them out, so you never get a burst. Pick how chatty the koala is:

| Setting | First slouch warning after | Warns again at most every | Any two notifications at least |
| --- | --- | --- | --- |
| Quiet | 60 s | 10 min | 5 min apart |
| Normal (default) | 30 s | 5 min | 3 min apart |
| Strict | 15 s | 2 min | 1 min apart |

A single good reading doesn't end a slouch (posture has to stay good for 10 seconds), and the koala only cheers after a warning you actually saw, at most once every 20 minutes on Normal. **Snooze** silences notifications and chimes for 15 minutes, 30 minutes, 1 hour or until 8 am tomorrow; your posture is still tracked and logged, and the koala wears a "Zzz" until it ends.

**Focus sessions.** Choose **Start focus session** (calibrate first). Pick the focus length (25, 30, 45, 60, 90 minutes or any custom 1-240) and the break length (5, 10, 15, 20 or custom). When focus ends you get a notification and a chime. The break clock then runs **only while the camera sees an empty chair**, so you really have to step away. You can skip the break, stop the session, add 5 minutes, or turn on auto-start for the next session (off by default). The timer can count down or count up, and can be shown in the menu bar or hidden (on Windows/Linux it sits under the koala).

**Music.** Pick one sound for focus and another for breaks: lo-fi, soft jazz chords, piano, ambient, rain, brown noise, silence, or **My music folder** (shuffled; mp3, m4a, wav and more on macOS; mp3, flac, ogg, wav and aiff on Windows/Linux). The built-in sounds are generated in code, so there is nothing to download or license. Volume and an on/off switch are in the menu, and **Play music now** lets you try a sound outside a session.

**Water.** A reminder every 30, 45, 60 or 90 minutes. The timer only runs while the camera sees you at your desk (away, paused or asleep doesn't count), and **I drank water** restarts it and adds to today's glass count.

**Nail biting (beta).** Off until you switch it on. It notices fingertips staying at your mouth for about two seconds and reminds you again while your hand stays up: **low** habit every 45 seconds, **medium** every 15, **high** every 5. It detects fingers at the mouth, not biting, so eating or resting your chin on your hand can trigger it. No calibration needed, and nothing leaves your machine.

### The dashboard

`slouchbuddy dashboard` opens a cosy eucalyptus-grove page (screenshot at the top) (light and dark themes) with a koala whose mood follows your average score, soft cards, drifting leaves, and:

- the score over time by **day, week, month or year**, with a picker for the exact period
- good-posture percentage, longest bad streak and sessions tracked
- your most frequent issues and a session-by-session trend

### Alert sound

Alerts play a soft two-note chime. Hear the options with `slouchbuddy test-sound chime` (or `beep`, `Glass`, `Pop`, `Ping`, ...) and choose one with `ALERT_SOUND` in [`config.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/config.py): `"chime"`, `"beep"`, `"off"`, or the name of a macOS system sound.

### Windows and Linux

Everything works on all three platforms; the only difference is the front end. macOS has the menu bar koala. Windows and Linux get the koala card in the top-right corner, where messages appear in a speech bubble (with the chime) instead of system notifications, the focus timer sits under the koala, and snooze shows the "Zzz". `install-login` registers startup on each OS. macOS is where it is developed and used daily; CI tests all three, but Windows and Linux are untested on real machines, so bug reports are welcome.

### Where data is stored

Calibration, session logs, your menu settings (`settings.json`) and the generated music (`music/`, about 4 MB per sound, made the first time you use it) live in `~/.slouchbuddy/data/` (override with `SLOUCHBUDDY_HOME`). When running from a source checkout they stay in the repo's `data/` folder.

## How it works

The camera runs in a background process and the koala reads its status from small files, so the camera, the menu bar and the dashboard stay independent. The pipeline, module table and design notes are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Tests

```bash
pip install -r requirements-dev.txt   # lightweight: no camera or MediaPipe needed
pytest
```

250+ tests cover the analyzer, alerts, notification gate, focus sessions, music, coordinator, IPC, CLI and dashboard logic, and run in CI on Linux, Windows and macOS.

## Limitations

- Designed for a seated desk setup with your head and shoulders in frame; it isn't for lying down or for off-axis camera angles.
- Thresholds are hand-tuned defaults and may need adjusting for your camera and desk.
- The dashboard loads its fonts from Google Fonts and falls back to system fonts offline.
- Focus sessions need calibration, and the "empty chair" check relies on the pose tracker not seeing anyone; someone else walking past, or you standing just out of frame, can look the same.
- Nail-biting detection is a beta: it sees fingers near the mouth, not biting, and its distance threshold is a hand-tuned default.
- The built-in music is simple generated loops (a chord progression, not a band). For real jazz or anything else, point it at your own music folder.

## Tech stack

Python, OpenCV, MediaPipe (Pose and Hands), NumPy, pandas, Pillow, Streamlit, Plotly, tkinter, rumps and AppKit (macOS menu bar and sound playback), sounddevice and soundfile (music on Windows and Linux), pytest, GitHub Actions
