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

The koala is drawn entirely in code ([`koala.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/koala.py)), so there are no image assets, and its personality is a small, tested state machine ([`buddy_brain.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/buddy_brain.py)): it waits before commenting, doesn't repeat itself, and only praises a recovery that was worth praising.

### Menu features

Everything here lives in the koala's menu (the menu bar on macOS, a right-click on the card on Windows and Linux), and your choices are remembered between runs. The menus are the same everywhere; the few differences are noted below.

**Notifications.** Every message goes through one gatekeeper that spaces them out, so you never get a burst. Pick how chatty the koala is:

| Setting | First slouch warning after | Warns again at most every | Any two notifications at least |
| --- | --- | --- | --- |
| Quiet | 60 s | 10 min | 5 min apart |
| Normal (default) | 30 s | 5 min | 3 min apart |
| Strict | 15 s | 2 min | 1 min apart |

A single good reading doesn't end a slouch (posture has to stay good for 10 seconds), and the koala only cheers after a warning you actually saw, at most once every 20 minutes on Normal. **Snooze** silences notifications and chimes for 15 minutes, 30 minutes, 1 hour or until 8 am tomorrow; your posture is still tracked and logged, and the koala wears a "Zzz" until it ends.

**Focus sessions.** Choose **Start focus session** (calibrate first, so the camera can tell an empty chair from you). Pick the focus length (25, 30, 45, 60 or 90 minutes, or any number from 1 to 240 with *Custom*) and the break length (5, 10, 15, 20 or custom). When focus ends you get a notification and a chime; the break clock then runs **only while the camera sees an empty chair** (it has to look empty for about 10 seconds to count as you leaving). If you're still sitting there, the koala checks in a minute and a half later, then every few minutes. You can skip the break, stop the session or add 5 minutes of focus, and a toggle starts the next session automatically after a break (off by default). Posture alerts and water reminders stay quiet during a break. The timer can **count down** (time left) or **count up** (time so far out of the total), and can be hidden from the menu bar (on Windows/Linux it shows on a small row under the koala); the koala menu always shows it.

**Music.** Choose a sound for focus and another for breaks: lo-fi chill, soft jazz chords, gentle piano, an ambient pad, rain, brown noise, silence, or **My music folder** (shuffled: mp3, m4a, wav and more on macOS; mp3, flac, ogg, wav and aiff on Windows and Linux). The built-in sounds are synthesized in code ([`music_gen.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/music_gen.py)) as seamless 64-second loops, rendered once on first use and cached, so there are no recordings to license. Music fades in and out, has a volume setting and an on/off switch, and **Play music now** lets you try a sound outside a session. It plays through a separate path from the alert chime, so alerts never cut it off. On macOS it uses the built-in sound player; on Windows and Linux it streams through `sounddevice`.

**Water.** A reminder every 30, 45, 60 or 90 minutes. The timer only runs while the camera sees you at your desk (away, paused or asleep doesn't count), and **I drank water** restarts it and adds to today's glass count.

**Nail biting (beta).** Off until you switch it on. It then runs MediaPipe hand tracking and notices when your fingertips stay at your mouth for about two seconds (distance is measured relative to your head, so it works at any distance from the camera). If your hand doesn't come down you're reminded again, as often as your habit needs: **low** every 45 seconds, **medium** every 15, **high** every 5. It detects *fingers at the mouth*, not biting itself, so eating, drinking or resting your chin on your hand can set it off. It needs no calibration, and nothing leaves your machine.

### The dashboard

`slouchbuddy dashboard` opens a cosy eucalyptus-grove page (screenshot at the top) (light and dark themes) with a koala whose mood follows your average score, soft cards, drifting leaves, and:

- the score over time by **day, week, month or year**, with a picker for the exact period
- good-posture percentage, longest bad streak and sessions tracked
- your most frequent issues and a session-by-session trend

### Alert sound

Alerts play a soft two-note chime. Hear the options with `slouchbuddy test-sound chime` (or `beep`, `Glass`, `Pop`, `Ping`, ...) and choose one with `ALERT_SOUND` in [`config.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/config.py): `"chime"`, `"beep"`, `"off"`, or the name of a macOS system sound.

### Windows and Linux

Everything works on all three platforms: the monitor, the dashboard and every option in [Menu features](#menu-features). The only difference is the front end: macOS has the menu bar koala, while Windows and Linux get the koala card in the top-right corner. On the card, messages appear in the speech bubble (with the chime) instead of as system notifications, the focus timer shows on a small row under the koala, and snooze puts the "Zzz" over the koala. The shared logic lives in [`coordinator.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/coordinator.py), so the card and the menu bar are two thin front ends over the same behaviour. `install-login` registers startup via the registry (Windows) or an autostart entry (Linux). macOS is where it's developed and used daily; CI runs the tests on all three systems, but the Windows and Linux camera, window, dialog and audio behaviour (including the new music player and the card's menus) is untested on real machines, so bug reports are very welcome.

### Where data is stored

Calibration, session logs, your menu settings (`settings.json`) and the generated music (`music/`, about 4 MB per sound, made the first time you use it) live in `~/.slouchbuddy/data/` (override with `SLOUCHBUDDY_HOME`). When running from a source checkout they stay in the repo's `data/` folder.

## How it works

```
webcam frame -> MediaPipe Pose (33 landmarks) -> PostureDetector (metrics)
             -> analyze_posture(current, baseline) -> status + score
             -> BadPostureTracker (sustained-bad + cooldown) -> chime
             -> status file -> koala (menu bar / card) -> BuddyBrain -> mood + comment
             -> NotificationGate (spacing, snooze) -> notification + chime
             -> SessionLogger (CSV) -> dashboard

webcam frame -> MediaPipe Hands (only if nail-biting watch is on) -> fingers at the mouth?
             -> NailBitingTracker -> alert counter in the status file -> menu bar -> gate

status file (no_pose = empty chair) -> Coordinator -> FocusSession (focus / break / away time)
                                                   -> WaterReminder, NotificationGate, BuddyBrain
                                                   -> MusicController (what to play, fades)
                                                   -> front end (menu bar or card) draws a Frame
                                       music -> macOS sound player / sounddevice (Windows, Linux)
```

The camera runs in a background process; the menu bar app and the koala card are thin front ends that read its status and send it commands (calibrate, pause, ...) through small files ([`ipc.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/ipc.py)).

| Module | Responsibility |
| --- | --- |
| `pose_detection.py` | Turns landmarks into normalized metrics (shoulder imbalance, head offset, tilt, mouth width, head-above-shoulders) |
| `posture_analyzer.py` | Compares metrics to the calibrated baseline; produces the status and weighted score |
| `alert_tracker.py` | Pure state machine for "bad for N seconds" plus alert cooldown (injectable clock) |
| `app.py` | The camera loop; runs in the foreground or hidden in the background |
| `koala.py` | Draws the animated koala (Pillow): six moods shared by the menu bar, the card and the dashboard |
| `buddy_brain.py` | The koala's personality: monitor status in, mood and comment out |
| `menubar.py` / `buddy.py` | The macOS menu bar app and the tkinter koala card (with the full right-click menu) |
| `ipc.py` / `launcher.py` | File-based status and commands; helpers that start the monitor and dashboard |
| `notifications.py` | Desktop notifications and the alert chime |
| `coordinator.py` | Platform-neutral behaviour behind the Windows/Linux card: status in, messages, sessions, music and every menu choice out |
| `audio_backend.py` | Music playback for Windows and Linux (`sounddevice`, plus `soundfile` for mp3/flac/ogg) |
| `notify_gate.py` | The notification gatekeeper: Quiet/Normal/Strict spacing and snooze |
| `settings.py` / `dialogs.py` | The saved menu choices (JSON) and small native dialogs |
| `focus_session.py` | Focus/break state machine with the empty-chair break check and count-up/down display |
| `water_reminder.py` | Desk-time water timer and the daily glass count |
| `music.py` / `music_gen.py` | What should be playing and how (fades, folder shuffle); the generated sounds |
| `nail_biting.py` | Fingers-at-the-mouth geometry and the habit-based alert timing |
| `calibration.py` / `session_logger.py` | JSON baseline and CSV session persistence |
| `dashboard*.py` | Streamlit analytics, theme and artwork |
| `launch_agent.py` / `cli.py` | Start-at-login on each OS and the `slouchbuddy` command |

Design notes:

- Metrics are compared against *your* baseline rather than fixed angles, because a laptop camera's height and tilt change what "upright" looks like in the frame.
- Each score factor starts losing points only once it crosses its threshold and bottoms out at 2x the threshold, so small natural movement doesn't tank the score.
- Anything with timing or decisions (alerts, the notification gate, focus sessions, the water timer, music fades, nail-biting timing, the koala's mood, wake detection, dashboard aggregation) is a pure function or state machine with an injectable clock, so it's unit-tested without a camera, a display or speakers.
- Notifications never bypass the gatekeeper: one place decides spacing and snooze, so adding a new reminder can't make the koala chattier by accident.
- The generated music uses frequency-domain noise shaping and whole-cycle tones so every loop is seamless, and the sounds are deterministic.
- All thresholds live in [`config.py`](https://github.com/HardiParikh1/slouchbuddy/blob/main/src/slouchbuddy/config.py).

## Tests

```bash
pip install -r requirements-dev.txt   # lightweight: no camera or MediaPipe needed
pytest
```

The suite (250+ tests) covers the analyzer and scoring, the alert tracker, the notification gate and snooze, the koala's behaviour and rendering, focus sessions, the water timer, the music engine, the audio backend and generated sounds, the coordinator, nail-biting detection logic, the menu bar wiring, the IPC channel, calibration and session persistence, the alert sound, the CLI and login items, and the dashboard's aggregation and artwork. CI runs it on Linux, Windows and macOS, and builds the package.

## Limitations

- Designed for a seated desk setup with your head and shoulders in frame; it isn't for lying down or for off-axis camera angles.
- Thresholds are hand-tuned defaults and may need adjusting for your camera and desk.
- The dashboard loads its fonts from Google Fonts and falls back to system fonts offline.
- Focus sessions need calibration, and the "empty chair" check relies on the pose tracker not seeing anyone; someone else walking past, or you standing just out of frame, can look the same.
- Nail-biting detection is a beta: it sees fingers near the mouth, not biting, and its distance threshold is a hand-tuned default.
- The built-in music is simple generated loops (a chord progression, not a band). For real jazz or anything else, point it at your own music folder.
- On Windows and Linux, system notifications aren't used by the card (it shows a speech bubble), `.m4a` music files aren't supported (use mp3, flac, ogg or wav), and the card's dialogs and audio haven't been tried on real machines yet.

## Tech stack

Python, OpenCV, MediaPipe (Pose and Hands), NumPy, pandas, Pillow, Streamlit, Plotly, tkinter, rumps and AppKit (macOS menu bar and sound playback), sounddevice and soundfile (music on Windows and Linux), pytest, GitHub Actions
