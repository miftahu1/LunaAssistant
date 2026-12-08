# Luna: a desktop assistant with a chibi catgirl

Luna sits in a corner of your screen, wakes up when you say **"Luna"**, and does small
jobs for you: play and pause music, open and close apps, tell the time, set timers and
alarms, check the weather, take notes, and more. Her poses change with what she is doing
(idle, listening, thinking, working, happy, sad, surprised, talking, sleeping...).

Luna is free and open source (MIT). It is built with Python and PySide6, and it was made
for Windows first.

## Features

- **Wake word**: say "Luna", then your command. Or say it all at once: *"Luna, what time is it?"*
- **Her own voice**: a free, offline neural voice ([Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M)),
  with a setting for pitch, speed and voice. Falls back to your system voice if needed.
- **Desktop companion**: drag her anywhere, resize her, hide her at the screen edge, and
  use the tray icon or right-click menu.
- **Everyday commands**: time and date, music control, volume, apps and websites, screenshots,
  battery, lock screen, folders, and more. See [What you can say](#what-you-can-say).
- **Info**: weather, short Wikipedia summaries, and maths.
- **Productivity**: timers, alarms, notes, and "say that again".
- **Fun**: coin flips, dice, random numbers, fun facts, encouragement, and jokes.
- **Focus**: pomodoro sessions (work, then a break), repeating reminders such as "remind me every 30 minutes to stretch".
- **Lists**: a shopping list you can add to, read and clear.
- **Conversions**: units (length, weight, volume, temperature) and currency rates.
- **Words**: short dictionary definitions.
- **Countdown above her head**: after she sets a timer she asks if you want to see the countdown.
- **Understands rewording**: "turn the volume up", "set a countdown" and "screen grab" all work, and small typos in key words are forgiven.

## Setup (Windows)

1. Install **Python 3.11 or 3.12** from [python.org](https://www.python.org/downloads/).
   Tick **Add python.exe to PATH** in the installer. (Luna is tested on 3.11.)
2. Get the code: download it from GitHub, or run `git clone <repository-url>`.
3. Open a terminal in the Luna folder and install the dependencies:
   ```
   pip install -r requirements.txt
   ```
4. Start her:
   - double-click `start_luna.bat` (no console window), or
   - run `start_luna_debug.bat` (shows a console, so you can see what she hears).

The first time she starts, she downloads her voice (about 340 MB) and shows the progress in
her speech bubble. You can also download it ahead of time with `python tools/get_voice.py`.

To have her start with Windows, right-click her and choose **Start with Windows**, or run
`python main.py --autostart on` (undo with `off`).

### macOS and Linux (experimental)

`./start_luna.sh` starts Luna on macOS and Linux. Some features need extra tools: app
closing, music control and volume use AppleScript, `playerctl` and `pactl` there. Only the
Windows build is packaged and tested regularly.

## Using her

| Do this | What happens |
|---|---|
| **Drag** her | moves her anywhere (she remembers the spot) |
| **Mouse wheel** over her | bigger / smaller |
| Hover, drag the **round grip at her top-left** | resize (drag up-left to grow) |
| Hover, click the **x at her top-right** | close Luna |
| **Click** her | she reacts |
| **Touch** her while a timer or alarm rings | stops the ringing |
| **Click the green tick or red cross** above her head | answers yes or no to her question (for example, showing the countdown) |
| **Double-click** her | talk right now, no wake word needed |
| **Right-click** her | menu: size, corner, mute mic, type a command, hide, quit |
| Tray icon | bring her back if hidden, mute, quit |

## What you can say

Say **"Luna"** and wait for her to perk up, then give the command. Or say it all in one go.

- **Time**: "what time is it", "what's the date"
- **Music**: "next song", "previous song", "pause", "play", "play Shape of You" (opens a search)
- **Volume**: "volume up", "volume down", "set volume to 40", "mute"
- **Apps**: "open Chrome", "open Spotify", "open Calculator", "close Chrome", "force close Notepad"
- **Web**: "open YouTube", "open github.com", "search for cute cats", "google python tutorials on YouTube"
- **Timers and alarms**: "set a timer for 5 minutes", "remind me in 10 minutes to call mom",
  "wake me up at 7 am", "remind me at 5 pm to call mom", "cancel the alarm"
- **Weather**: "what's the weather", "weather in London", "will it rain tomorrow"
- **Look things up**: "what is the Mona Lisa", "who is Marie Curie" (short Wikipedia summaries)
- **Maths**: "what is 15 times 3", "what's 20 percent of 450", "what is 2 to the power of 8"
- **Notes**: "take a note buy milk", "read my notes", "clear my notes"
- **Fun**: "flip a coin", "roll a 20 sided die", "pick a number between 1 and 10"
- **Computer**: "take a screenshot", "lock the computer", "what's my battery", "how's my computer doing"
- **Folders**: "open downloads", "open my documents", "show my pictures folder"
- **Repeat**: "say that again"
- **Countdown**: after "set a timer for 5 minutes" she asks if you want to see it. A green tick and
  red cross appear above her head: click them, or say "yes" or "no".
- **Pomodoro / focus**: "start a pomodoro", "start a 50 minute focus session", "stop the focus session"
- **Repeating reminders**: "remind me every 30 minutes to drink water", "stop reminding me"
- **Shopping list**: "add eggs and milk to my shopping list", "what's on my shopping list",
  "remove milk from my shopping list", "clear my shopping list"
- **Conversions**: "convert 5 kilometres to miles", "100 fahrenheit in celsius", "10 dollars to rupees"
- **Words**: "define serendipity", "what does ephemeral mean"
- **Fun**: "tell me a fun fact", "motivate me"
- **Sites**: many more names now work, such as "open chat gpt", "open facebook", "open fb", "open discord",
  "open notion" and "open flipkart"
- **Luna herself**: "bigger", "smaller", "move to the top left", "hide", "come back",
  "stop listening", "go to sleep", "tell me a joke", "what can you do", "goodbye"

Say "what can you do" (or just "help") and she speaks a short summary while the full, categorised list
appears in her speech bubble.

## Settings

Settings live in `%USERPROFILE%\.luna\config.json` on Windows (or `~/.luna/config.json`
elsewhere). The file is created the first time she runs. Only write the settings you want to
change; everything else keeps its default.

| Setting | Meaning |
|---|---|
| `mic_index` | which microphone; run `python main.py --list-mics` and put the number here |
| `mic_threshold` | raise it if she reacts to noise, lower it if she misses your voice (default 350) |
| `extra_wake_words` | spellings of "Luna" you see in the log that she mis-hears, e.g. `["looner"]` |
| `custom_apps` | your own shortcuts: `{"my game": "C:\\Games\\game.exe"}` then say "open my game" |
| `music_service` | `"spotify"` or `"youtube"` for "play <song>" |
| `tts_engine` | `"kokoro"` (her offline neural voice, the default) or `"system"` (your system voice) |
| `kokoro_voice` | which voice: `af_heart`, `af_nicole`, `af_sky`, `af_bella`, `af_sarah`, `af_nova`, `af_aoede`, ... |
| `kokoro_pitch` | `1.0` natural, about `1.1` to `1.15` brighter and cuter |
| `kokoro_speed` | `1.0` normal, `0.9` slower, `1.2` faster |
| `kokoro_lang` | `"en-us"`, or `"en-gb"` for the British voices (`bf_*`, `bm_*`) |
| `weather_city` | the city for "what's the weather" when you don't name one, e.g. `"London"` |
| `voice_name` | only for `tts_engine` `"system"`: part of a Windows voice name, e.g. `"zira"` |
| `speak_replies` | `false` to make her silent (speech bubbles only) |
| `ring_max_minutes` | how long a timer or alarm rings if you never touch her (default 5; `0` = until touched) |
| `sleep_after_sec` | how long before she dozes off (default 150) |
| `language` | speech recognition language, e.g. `"en-IN"` (default `"en-US"`) |

## Privacy

Luna is designed so that as little as possible leaves your computer. Here is exactly what does:

- **Your voice** is sent to Google's free web speech service to turn it into text. Nothing is
  recognised offline. Don't use Luna near anything you wouldn't say to a web service.
- **Weather** requests send the city name to [Open-Meteo](https://open-meteo.com).
- **Currency** conversions ask [ExchangeRate-API](https://www.exchangerate-api.com) for rates. The
  currency code is sent, nothing about you.
- **Definitions** send the word you asked about to the [Free Dictionary API](https://dictionaryapi.dev).
- **Wikipedia** summaries send the topic to Wikipedia.
- **Web searches** open your browser with the search, so they follow your browser's privacy settings.
- **Her voice** (Kokoro) runs entirely on your computer after the one-time download.

Your notes, settings and logs stay in your `.luna` folder. Notes are plain text, not encrypted.
The log (`~/.luna/luna.log`) records the text of what she heard (never the audio), so check it
for private words before you share it.

## Which pose plays when

All of this lives in `animations.py`; change it freely.

| State | Poses |
|---|---|
| Idle | standing, blinking, content (cycles); coffee break now and then |
| Heard "Luna" | "!!" pop, then sound-wave listening pose |
| Recognising | "..." thinking |
| Doing a task | typing at the laptop (terminal window pops up) |
| Task failed | "!!" with smoke, then sad |
| Success / friendly | cheering, heart hug |
| Didn't understand | "?" pose |
| Talking | talking poses, matched to the mood of her reply |
| Idle for a while | drowsy (lying on laptop), then asleep (zZ) |
| Hide | peeks from the screen edge |
| Start up / quit | summoning circle / angel |

## Good to know (limits)

- **Needs internet for listening**, because speech recognition uses Google's service. Her voice works offline.
- **Weather** is current conditions, or tomorrow's range. **Wikipedia** summaries are best for
  facts about people, places and things. Both use English.
- **Her voice takes a moment** to load when she starts. Try another `kokoro_voice` if you prefer.
- **Play / pause is a toggle** on Windows: Luna presses the media key and can't see whether music
  is playing, so "pause" while paused will start it.
- **"Play <song>" opens a search** in Spotify (or YouTube). It can't press play inside Spotify for you.
- **Closing apps is polite**: she asks the app to close. If it wants to save something first, she
  tells you. "Force close X" really kills it.
- Her microphone is ignored while she talks or rings, so she won't trigger herself.
- **Timers and alarms ring** with a soft chime until you touch her, or until `ring_max_minutes` has passed.
- **Speech bubbles** go away after about the time it takes to read them. **Longer messages** (over 100
  characters) stay up for 1 minute 30 seconds and get a small × in the top-right corner, so you can close
  them sooner. A question stays up while its tick and cross are showing.
- **Understanding has limits.** She knows many ways of saying each request and forgives small typos
  in key words, but she can't follow every possible sentence. If she doesn't understand you, try saying
  it more simply.
- **Currency rates** update once a day, and conversions use a rate that is up to an hour old.
- **Definitions** come from a free service run by a single volunteer, so they can be slow or
  unavailable at times.

## Troubleshooting

- **She never reacts to "Luna"**: run `start_luna_debug.bat` and watch the `heard:` lines.
  If she hears "looner" or "lunar", add that to `extra_wake_words` (a few are built in).
  If nothing is heard, set `mic_index`, or lower `mic_threshold`.
- **"I can't reach the speech service"**: check your internet connection.
- **Her voice didn't download**: check your connection, then restart her. Or run
  `python tools/get_voice.py` to see the error on screen.
- **She still uses a system voice**: the log (`~/.luna/luna.log`) says "Kokoro is not available"
  if something is missing. Run `pip install -r requirements.txt` again, then restart her.
- **Her voice is too deep or too high**: change `kokoro_pitch` (try 1.0 to 1.2) and `kokoro_voice`.
- **Apple Silicon Mac**: if recognition fails, `brew install flac`.

Logs are always in `~/.luna/luna.log`. When you report a bug, include the relevant lines, but
remove anything private (the `heard:` lines show what you said).

## Make her an app (Windows)

You can turn Luna into a normal Windows program with a Start menu entry and an uninstaller.

1. Run `build_exe.bat` from the Luna folder. It builds `dist\Luna\Luna.exe` with PyInstaller
   (about 10 minutes the first time). The `dist\Luna` folder is the whole app.
2. Optional installer: install [Inno Setup 6](https://jrsoftware.org/isinfo.php), open
   `installer\luna.iss` and press **Compile**. You get `installer_output\LunaSetup.exe`.
3. Run `LunaSetup.exe` on any Windows PC. The installer can add a desktop icon and a
   "start when I sign in" option.

Notes:
- Windows may show a "Windows protected your PC" warning, because the app isn't code-signed.
  Click **More info**, then **Run anyway**.
- Her settings and downloaded voice are kept in `%USERPROFILE%\.luna`, so uninstalling keeps them.
  Delete that folder to start fresh.

## Development

Luna has no build step for running from source. To work on it:

```
pip install -r requirements.txt
python main.py --debug
python tests/run_all.py
```

The tests need only numpy and psutil. They run offline and don't touch your real `.luna` folder.

### Project layout

| Path | What it is |
|---|---|
| `main.py` | entry point, the window, tray icon and menus |
| `commands.py` | turns what you said into an action and a reply, including timers and lists (add new commands here) |
| `voice.py` | listening (microphone and wake word), speaking (her voices) and the ringing chime |
| `voice_setup.py` | downloads her voice files on first run |
| `system_ops.py` | things she does on your computer: apps, media, volume, folders, screenshots |
| `web_info.py` | weather, Wikipedia, currency and dictionary lookups |
| `understand.py` | rewords paraphrases and fixes small typos, so she understands the same request said differently |
| `overlay.py`, `animations.py`, `sprites.py` | her on-screen appearance and poses |
| `config.py` | default settings and where files are stored |
| `assets/` | her sprite artwork (see [Credits and licences](#credits-and-licences)) |
| `tools/` | `get_voice.py` (download her voice), `slice_sprites.py` (cut the sprite sheet) |
| `tests/` | automated tests |
| `installer/` | Inno Setup script for the Windows installer |

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) first, and the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Credits and licences

- Luna's code is licensed under the **MIT License** (see [LICENSE](LICENSE)).
- Her artwork in `assets/` is **not** covered by the MIT License. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Her voice is **Kokoro-82M** (Apache-2.0), run with **kokoro-onnx** (MIT).
- Weather data by [Open-Meteo.com](https://open-meteo.com) (CC BY 4.0).
- Summaries come from **Wikipedia** (CC BY-SA 4.0).
- Exchange rates by [ExchangeRate-API](https://www.exchangerate-api.com).
- Definitions from the [Free Dictionary API](https://dictionaryapi.dev).

Full list of dependencies and their licences: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Author

Made by **Miftahul Hussain**.

- Email: [miftahulhussain43@gmail.com](mailto:miftahulhussain43@gmail.com)
- Portfolio: [miftahul.in](https://miftahul.in)
