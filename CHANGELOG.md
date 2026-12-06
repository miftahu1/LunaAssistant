# Changelog

All notable changes to Luna are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/),
and the project uses [semantic versioning](https://semver.org/).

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
