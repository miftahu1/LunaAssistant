"""Settings. User overrides live in ~/.luna/config.json (created on first run)."""
import json
import os
import sys

if getattr(sys, "frozen", False):
    APP_DIR = sys._MEIPASS          # packaged app: PyInstaller unpacks bundled files here
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
SPRITE_DIR = os.path.join(APP_DIR, "assets", "sprites")
USER_DIR = os.path.join(os.path.expanduser("~"), ".luna")
CONFIG_PATH = os.path.join(USER_DIR, "config.json")
LOG_PATH = os.path.join(USER_DIR, "luna.log")
MODEL_DIR = os.path.join(USER_DIR, "models")   # voice files live here (tools/get_voice.py)

DEFAULTS = {
    # --- look & position (saved automatically when you move/resize her) ---
    "height": 170,              # sprite height in pixels
    "x": None,
    "y": None,
    "always_on_top": True,

    # --- voice ---
    "language": "en-US",        # speech recognition language
    "mic_index": None,          # run `python main.py --list-mics`, then put the number here
    "mic_threshold": 350,       # raise if she hears noise as speech, lower if she misses you
    "listen_timeout_sec": 7,    # how long she waits for a command after hearing "Luna"
    "muted": False,
    "speak_replies": True,      # read replies out loud
    "ring_max_minutes": 5,      # a timer or alarm rings until you touch her; it stops by itself after this (0 = never)
    "extra_wake_words": [],     # add mis-hearings of "Luna" that you notice in the log

    # --- her voice ---
    "tts_engine": "kokoro",     # "kokoro" (free neural voice) or "system" (Windows/macOS voice)
    "kokoro_voice": "af_heart", # af_heart, af_nicole, af_sky, af_bella, af_sarah, af_nova, af_aoede ...
    "kokoro_lang": "en-us",     # "en-gb" for the British voices (bf_*, bm_*)
    "kokoro_speed": 1.0,        # 0.8 = slower, 1.2 = faster
    "kokoro_pitch": 1.1,        # higher = brighter and cuter; 1.0 = natural
    "voice_name": "",           # only for tts_engine "system": part of a voice name, e.g. "zira"
    "speech_rate": 185,         # only for tts_engine "system"

    # --- info ---
    "weather_city": "",         # used for "what's the weather" when you don't name a place, e.g. "London"

    # --- behaviour ---
    "sleep_after_sec": 150,     # idle time before she dozes off
    "greet_on_start": True,
    "music_service": "spotify", # "spotify" or "youtube" for "play <song name>"

    # --- your own apps: {"spoken name": "path, command or URL"} ---
    "custom_apps": {},
}


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except Exception as ex:  # corrupt file: keep defaults, don't crash
        print("config: could not read settings:", ex)
    return cfg


def save(cfg):
    try:
        os.makedirs(USER_DIR, exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        os.replace(tmp, CONFIG_PATH)
    except Exception as ex:
        print("config: could not save settings:", ex)
