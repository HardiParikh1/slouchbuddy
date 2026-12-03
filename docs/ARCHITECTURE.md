# How Slouchbuddy works

Design notes for people reading or changing the code. The user-facing guide is the [README](../README.md).

## Overview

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

The camera runs in a background process; the menu bar app and the koala card are thin front ends that read its status and send it commands (calibrate, pause, ...) through small files ([`ipc.py`](../src/slouchbuddy/ipc.py)).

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
- All thresholds live in [`config.py`](../src/slouchbuddy/config.py).

## Koala and personality

The koala is drawn entirely in code ([`koala.py`](../src/slouchbuddy/koala.py)), so there are no image assets. Its personality is a small, tested state machine ([`buddy_brain.py`](../src/slouchbuddy/buddy_brain.py)): it waits before commenting, doesn't repeat itself, and only praises a recovery that was worth praising.

## Platforms

The shared logic lives in [`coordinator.py`](../src/slouchbuddy/coordinator.py); the macOS menu bar and the Windows/Linux koala card are two thin front ends over the same behaviour. Music plays through NSSound on macOS and `sounddevice` elsewhere.
