# Changelog

All notable changes to Luna are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/),
and the project uses [semantic versioning](https://semver.org/).

## [1.1.0] - 2026-12

### Added
- Wake greetings are explicit: "Luna", "Hey Luna", "Yo Luna", "Hi Luna" and "Hello Luna" all wake her.
- More website names, including spoken variants such as "chat gpt", "fb" and "yt", and many more sites.
- Understanding: common paraphrases are rewritten ("turn the volume up", "set a countdown", "screen grab"),
  and small typos in key words are corrected ("timmer" becomes "timer").
- A countdown above her head: after a timer is set she asks whether to show it. Say yes to see it.
- Timers and alarms ring with a soft chime until you touch her.
- Pomodoro focus sessions with a break alarm.
- Repeating reminders ("remind me every 30 minutes to stretch").
- A shopping list.
- Unit conversions (length, weight, volume, temperature) and currency conversion.
- Dictionary definitions and fun facts and encouragement.
- A green tick and red cross appear above her head when she asks whether to show the countdown.
- "What can you do" shows a categorised list of everything she can do in her bubble, and she speaks a summary.

### Fixed
- Speech bubbles no longer vanish about a second and a half after she stops talking. This was the main
  cause of long replies disappearing before they could be read.
- Short speech bubbles go away after about the time it takes to read them. Longer messages (over 100 characters)
  stay up for 1 minute 30 seconds and get a × in the top-right corner to close them.
- A question from her stays up as long as its tick and cross.
- The countdown and the tick and cross now appear above her head instead of the middle of the screen.
- "Help" only answers when you ask for help, so "help me set a timer" sets a timer.

### Changed
- "Timer set" replies now ask about the countdown.
- Commands such as "stop the alarm" also silence a ringing alarm, and "stop reminding me" cancels reminders.

## [1.0.0] - 2026-12

First public release.

### Added
- Wake word ("Luna"), speech recognition, and a companion window with sprite animations.
- Her own offline voice (Kokoro-82M), with pitch, speed and voice settings, and a fallback to the
  system voice.
- The voice downloads on first run, with progress in her speech bubble.
- Commands: time and date, music control, volume, apps and websites, screenshots, battery, lock
  screen, folders, timers, alarms, weather, Wikipedia summaries, maths, notes, coin flips, dice,
  random numbers, computer health and "say that again".
- Start with Windows (right-click menu and installer option), a PyInstaller build script, and an
  Inno Setup installer script.
- Automated tests, runnable with `python tests/run_all.py`.
