import os, sys, types, tempfile
TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP
os.environ["USERPROFILE"] = TMP
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# --- minimal Qt stubs (PySide6 is not installed in this sandbox)
qtcore = types.ModuleType("PySide6.QtCore")
class QObject:
    def __init__(self, *a, **k): pass
class Signal:
    def __init__(self, *a): pass
    def emit(self, *a): pass
    def connect(self, *a): pass
class QTimer:
    @staticmethod
    def singleShot(ms, fn): pass
qtcore.QObject, qtcore.Signal, qtcore.QTimer = QObject, Signal, QTimer
pyside = types.ModuleType("PySide6"); pyside.QtCore = qtcore
sys.modules.update({"PySide6": pyside, "PySide6.QtCore": qtcore})

# --- fake sounddevice (records what would have been played)
played = []
sd = types.ModuleType("sounddevice")
sd.play = lambda samples, rate: played.append((len(samples), rate))
sd.wait = lambda: None
sys.modules["sounddevice"] = sd

# --- fake kokoro_onnx engine
import numpy as np
calls = []
class FakeKokoro:
    def __init__(self, model, voices):
        self.model, self.voices = model, voices
    def create(self, text, voice=None, speed=None, lang=None):
        calls.append(dict(text=text, voice=voice, speed=speed, lang=lang))
        if text == "boom":
            raise RuntimeError("engine exploded")
        return np.full(24000, 0.1, dtype="float32"), 24000
kk = types.ModuleType("kokoro_onnx"); kk.Kokoro = FakeKokoro
sys.modules["kokoro_onnx"] = kk

import config as C
import voice as V

fails = []
def check(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: fails.append(label)

# pitch shift keeps amplitude range, shortens by the factor, and is 1.0 = no change
x = np.sin(np.linspace(0, 40 * np.pi, 24000)).astype("float32")
y = V.pitch_shift(x, 1.25)
check(abs(len(y) - 24000 / 1.25) <= 1, f"pitch shift shortens audio ({len(y)} samples)")
check(y.dtype == np.float32 and np.max(np.abs(y)) <= 1.0001, "pitch shift keeps float32 range")

# 1) model files missing -> Kokoro is marked unavailable, the system voice is used instead
cfg = dict(C.DEFAULTS, tts_engine="kokoro")
tts = V.TTS(cfg)
tts._thread_alive = True
spoken_system = []
tts._speak_pyttsx3 = lambda text: spoken_system.append(text)
tts._run = lambda: None                      # don't start the worker loop in this test
engine = tts._ensure_kokoro()
check(engine is None and tts._kokoro_failed, "missing voice files -> Kokoro marked unavailable")
tts._speak("Hello there")
check(spoken_system == ["Hello there"], "missing voice files -> falls back to the system voice")

# 2) files present -> Kokoro used, with the configured voice, speed and pitch
os.makedirs(C.MODEL_DIR, exist_ok=True)
open(os.path.join(C.MODEL_DIR, V.KOKORO_MODEL), "wb").write(b"x")
open(os.path.join(C.MODEL_DIR, V.KOKORO_VOICES), "wb").write(b"x")
cfg = dict(C.DEFAULTS, tts_engine="kokoro", kokoro_voice="af_nicole", kokoro_speed=1.05, kokoro_pitch=1.2, kokoro_lang="en-us")
tts = V.TTS(cfg)
tts._run = lambda: None
fallback_log = []
tts._speak_pyttsx3 = lambda text: fallback_log.append(text)
tts._speak("Good morning!")
check(calls and calls[-1]["voice"] == "af_nicole" and calls[-1]["speed"] == 1.05 and calls[-1]["lang"] == "en-us",
      "Kokoro gets the configured voice, speed and language")
check(played and played[-1][1] == 24000, "audio is played at the engine's sample rate")
check(played[-1][0] == int(24000 / 1.2) or abs(played[-1][0] - 24000 / 1.2) <= 1, f"pitch 1.2 shortens playback ({played[-1][0]} samples)")
check(fallback_log == [], "no system-voice fallback when Kokoro works")

# 3) natural pitch (1.0) plays the audio untouched
cfg3 = dict(cfg, kokoro_pitch=1.0)
tts3 = V.TTS(cfg3); tts3._run = lambda: None
tts3._speak("Plain")
check(played[-1][0] == 24000, "pitch 1.0 leaves the audio unchanged")

# 4) runtime error on one reply -> system voice for that reply only; Kokoro still available afterwards
tts._speak("boom")
check(fallback_log[-1] == "boom", "a failing reply falls back to the system voice")
check(tts._kokoro is not None and not tts._kokoro_failed, "a single failure does not disable Kokoro")
tts._speak("Back again")
check(calls[-1]["text"] == "Back again", "Kokoro is used again for the next reply")

# 5) engine set to "system" never touches Kokoro
tts5 = V.TTS(dict(cfg, tts_engine="system")); tts5._run = lambda: None
n_calls = len(calls)
tts5._speak_pyttsx3 = lambda text: spoken_system.append("system:" + text)
tts5._speak("Using system")
check(len(calls) == n_calls and spoken_system[-1] == "system:Using system", "tts_engine 'system' skips Kokoro")

print("\nALL VOICE CHECKS PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
