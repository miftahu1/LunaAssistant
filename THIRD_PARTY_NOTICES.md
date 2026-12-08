# Third-party notices

Luna's own code is MIT licensed (see `LICENSE`). It uses the components below. Each keeps its own
licence. Check the licence of every dependency again before you publish a release, because
versions change.

## Artwork

- `assets/`: Luna's sprite artwork is **not** covered by the MIT License. It belongs to the
  project author, and all rights are reserved. You may run and study the project with it, but
  please ask before you reuse, redistribute or modify the artwork. Original art is very welcome as a
  replacement; see `CONTRIBUTING.md`.

## Voice and speech

| Component | Used for | Licence |
|---|---|---|
| Kokoro-82M (model weights) | her offline voice, downloaded on first run | Apache-2.0 |
| kokoro-onnx | runs the Kokoro model | MIT |
| eSpeak NG (via espeakng-loader and phonemizer) | turns text into sounds for Kokoro | GPL-3.0 |
| SpeechRecognition | speech recognition (Google web service) | BSD-3-Clause |
| pyttsx3 | fallback system voice | see the package's licence file |
| sounddevice | audio playback and recording | MIT |

eSpeak NG is licensed under the GPL. If you distribute built copies of Luna (for example, the
Windows app or installer), you must also follow the GPL terms for eSpeak NG, which include
making its source available. Its source is at https://github.com/espeak-ng/espeak-ng.

## User interface and system

| Component | Used for | Licence |
|---|---|---|
| PySide6 (Qt for Python) | windows, menus, tray icon | LGPL-3.0 (also GPL and commercial options) |
| numpy | audio processing | BSD-3-Clause |
| psutil | battery, CPU, memory and process checks | BSD-3-Clause |
| PyInstaller | builds the Windows app (build time only) | GPL-2.0 with a bootloader exception |
| Inno Setup | builds the Windows installer (build time only) | Inno Setup licence |

## Online services

| Service | Used for | Terms |
|---|---|---|
| Open-Meteo | weather | CC BY 4.0 (attribution: Open-Meteo.com) |
| Wikipedia | short article summaries | CC BY-SA 4.0 (text from Wikipedia) |
| Google speech web service | turns your voice into text | Google's terms of service |
| ExchangeRate-API (open access) | currency rates for conversions | free, no key; attribution to exchangerate-api.com is required |
| Free Dictionary API (dictionaryapi.dev) | word definitions | free, no key; a volunteer-run service |
