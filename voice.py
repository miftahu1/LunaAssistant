"""Ears and mouth.

Listener: keeps the mic open, detects when you speak (simple energy gate), sends each
phrase to Google's free speech-to-text, and reacts when it hears "Luna".
    "Luna, what time is it"   -> command in one breath
    "Luna" ... "next song"    -> she perks up, then takes the next phrase as the command

TTS: speaks replies with the system voice (pyttsx3, or say/espeak/PowerShell fallbacks).
While she talks the mic is ignored so she can't trigger herself.
"""
import collections
import difflib
import logging
import os
import queue
import re
import subprocess
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

import config as C

log = logging.getLogger("luna.voice")

WAKE_ALIASES = {"luna", "loona", "looner", "luner", "lunar", "lunah", "lunna", "lunaa", "lunas",
                "luna's", "lana", "lunnah", "loonah", "lunu", "lunna's", "lunar's", "luana"}


# Words that may come before the name and still count as calling her: "Hey Luna", "Yo Luna".
WAKE_GREETINGS = ("hey", "hi", "hiya", "heya", "hello", "ok", "okay", "yo", "oi")


def find_wake(text, extra=()):
    """(start, end) character span of the wake word in `text`, or None."""
    aliases = WAKE_ALIASES | {w.lower() for w in extra}
    for m in re.finditer(r"[A-Za-z']+", text):
        w = m.group(0).lower().strip("'")
        if w in aliases or (len(w) >= 4 and difflib.SequenceMatcher(None, w, "luna").ratio() >= 0.8):
            return m.start(), m.end()
    return None


def split_wake(text, extra=()):
    """None -> no wake word. "" -> only the wake word. Otherwise the command that followed it."""
    span = find_wake(text, extra)
    if not span:
        return None
    before = text[:span[0]].strip(" ,.!?")
    after = text[span[1]:].lstrip(" ,.!?:;-").strip()
    before = re.sub(r"^(?:" + "|".join(WAKE_GREETINGS) + r")\b[ ,]*", "", before, flags=re.I).strip()
    return after or (before if len(before.split()) >= 2 else "")


# ===================================================================== microphone
class Recorder:
    RATE = 16000
    BLOCK = 480                      # 30 ms

    def __init__(self, device=None, threshold=350):
        import numpy as np
        import sounddevice as sd
        self.np = np
        self.min_thr = float(threshold)
        self.noise = 150.0
        self.q = queue.Queue(maxsize=700)
        self.src_rate = self.RATE
        try:
            self.stream = sd.InputStream(samplerate=self.RATE, channels=1, dtype="int16",
                                         blocksize=self.BLOCK, device=device, callback=self._cb)
        except Exception:
            # Some devices refuse 16 kHz: open at their native rate and resample ourselves.
            info = sd.query_devices(device, "input")
            self.src_rate = int(info["default_samplerate"])
            self.stream = sd.InputStream(samplerate=self.src_rate, channels=1, dtype="int16",
                                         blocksize=int(self.src_rate * 0.03), device=device,
                                         callback=self._cb)

    def _cb(self, indata, frames, time_info, status):
        data = indata[:, 0]
        if self.src_rate != self.RATE:
            n = int(len(data) * self.RATE / self.src_rate)
            data = self.np.interp(self.np.linspace(0, len(data) - 1, n),
                                  self.np.arange(len(data)), data).astype("int16")
        try:
            self.q.put_nowait(data.copy())
        except queue.Full:
            pass

    def start(self):
        self.stream.start()

    def stop(self):
        try:
            self.stream.stop()
            self.stream.close()
        except Exception:
            pass

    def drain(self):
        try:
            while True:
                self.q.get_nowait()
        except queue.Empty:
            pass

    def capture(self, start_timeout, max_seconds=9.0, stop_check=None):
        """Wait up to start_timeout for speech, then record until ~0.9 s of silence.
        Returns raw 16-bit PCM bytes, or None if nobody spoke."""
        np = self.np
        pre = collections.deque(maxlen=10)       # keep 0.3 s before speech starts
        voiced = []
        speaking = False
        quiet_run = loud_run = 0
        speech_blocks = 0                        # blocks that were actually loud (not pre-roll / tail)
        hang = 30                                # 30 * 30 ms = 0.9 s of silence ends the phrase
        t0 = time.monotonic()
        t_speech = 0.0
        while True:
            if stop_check and stop_check():
                return None
            try:
                block = self.q.get(timeout=0.1)
            except queue.Empty:
                if not speaking and time.monotonic() - t0 > start_timeout:
                    return None
                continue
            rms = float(np.sqrt(np.mean(block.astype(np.float32) ** 2)))
            thr = max(self.min_thr, self.noise * 3.0)
            if not speaking:
                if rms < thr:
                    self.noise = 0.95 * self.noise + 0.05 * rms
                pre.append(block)
                loud_run = loud_run + 1 if rms > thr else 0
                if loud_run >= 3:
                    speaking = True
                    voiced = list(pre)
                    t_speech = time.monotonic()
                elif time.monotonic() - t0 > start_timeout:
                    return None
            else:
                voiced.append(block)
                if rms >= thr * 0.7:
                    speech_blocks += 1
                quiet_run = quiet_run + 1 if rms < thr * 0.7 else 0
                if quiet_run >= hang or time.monotonic() - t_speech > max_seconds:
                    break
        if speech_blocks < 8:                    # under ~0.25 s of real sound: a click, not a word
            return None
        return np.concatenate(voiced).tobytes()


# ===================================================================== listener
class Listener(QObject):
    wake = Signal()            # heard just "Luna": waiting for the command
    processing = Signal()      # got a phrase while waiting for a command; recognising
    command = Signal(str)      # a command (with or without the wake word)
    unclear = Signal()         # she was waiting but couldn't make out the words
    timeout = Signal()         # she was waiting but you said nothing
    error = Signal(str)        # recoverable problem (e.g. no internet)
    fatal = Signal(str)        # can't listen at all (e.g. no microphone)

    def __init__(self, cfg, busy_check):
        super().__init__()
        self.cfg = cfg
        self._busy = busy_check
        self._muted = bool(cfg.get("muted", False))
        self._stop = threading.Event()
        self._await_until = 0.0
        self._thread = None
        self._rec = None

    @property
    def muted(self):
        return self._muted

    def set_muted(self, muted):
        self._muted = bool(muted)
        if muted:
            self._await_until = 0.0

    def start(self):
        self._thread = threading.Thread(target=self._run, name="luna-listener", daemon=True)
        self._thread.start()

    def is_alive(self):
        return self._thread is not None and self._thread.is_alive()

    def stop(self):
        self._stop.set()
        if self._rec:
            self._rec.stop()

    def listen_now(self):
        """Push-to-talk: treat the next phrase as a command, no wake word needed."""
        self._muted = False
        self._await_until = time.monotonic() + float(self.cfg.get("listen_timeout_sec", 7))

    # ------------------------------------------------------------------ worker
    def _run(self):
        try:
            self._rec = Recorder(self.cfg.get("mic_index"), self.cfg.get("mic_threshold", 350))
            self._rec.start()
            import speech_recognition as sr
        except Exception as ex:
            log.exception("microphone/speech setup failed")
            self.fatal.emit(f"I couldn't start listening ({ex}). You can still type commands from my right-click menu.")
            return
        rec = self._rec
        recognizer = sr.Recognizer()
        last_net_error = 0.0
        extra = self.cfg.get("extra_wake_words", [])
        log.info("listening for the wake word")

        def should_abort():
            return self._stop.is_set() or self._muted or self._busy()

        while not self._stop.is_set():
            if self._muted or self._busy():
                rec.drain()
                time.sleep(0.08)
                continue
            now = time.monotonic()
            awaiting_at_start = now < self._await_until
            wait = max(0.3, self._await_until - now) if awaiting_at_start else 0.8
            raw = rec.capture(wait, stop_check=should_abort)
            if raw is None:
                if awaiting_at_start and time.monotonic() >= self._await_until:
                    self._await_until = 0.0
                    self.timeout.emit()
                continue
            awaiting = awaiting_at_start or time.monotonic() < self._await_until
            if awaiting:
                self.processing.emit()
            try:
                text = recognizer.recognize_google(
                    sr.AudioData(raw, Recorder.RATE, 2), language=self.cfg.get("language", "en-US")).strip()
            except sr.UnknownValueError:
                if awaiting:
                    self._await_until = 0.0
                    self.unclear.emit()
                continue
            except sr.RequestError as ex:
                log.warning("speech service error: %s", ex)
                if awaiting:
                    self._await_until = 0.0
                    self.unclear.emit()
                if time.monotonic() - last_net_error > 60:
                    last_net_error = time.monotonic()
                    self.error.emit("I can't reach the speech service. Check your internet connection.")
                continue
            except Exception:
                log.exception("recognition failed")
                continue

            log.info("heard: %s", text)
            cmd = split_wake(text, extra)
            if awaiting:
                self._await_until = 0.0
                if cmd is None:
                    self.command.emit(text)               # no wake word needed now
                elif cmd:
                    self.command.emit(cmd)
                else:                                     # said "Luna" again: keep waiting
                    self._await_until = time.monotonic() + float(self.cfg.get("listen_timeout_sec", 7))
                    self.wake.emit()
                continue
            if cmd is None:
                continue                                  # not for me
            if cmd:
                self.command.emit(cmd)
            else:
                self._await_until = time.monotonic() + float(self.cfg.get("listen_timeout_sec", 7))
                self.wake.emit()


# ===================================================================== ringing
AUDIO_LOCK = threading.Lock()     # held while anything plays, so speech and the chime take turns
CHIME_RATE = 44100


def make_chime(sample_rate=CHIME_RATE):
    """A soft, bell-like arpeggio (C6, E6, G6, C7) that fades out. Mono float32 samples."""
    import numpy as np
    sr = sample_rate
    notes = [1046.50, 1318.51, 1567.98, 2093.00]
    onsets = [0.0, 0.16, 0.32, 0.48]
    out = np.zeros(int(sr * 2.4), dtype=np.float32)
    for freq, onset in zip(notes, onsets):
        n = int(sr * 1.9)
        t = np.arange(n) / sr
        env = np.exp(-3.2 * t) * (1.0 - np.exp(-t / 0.004))           # quick soft attack, long fade
        tone = (np.sin(2 * np.pi * freq * t)
                + 0.35 * np.sin(2 * np.pi * 2 * freq * t)              # gives the bell its shimmer
                + 0.12 * np.sin(2 * np.pi * 3 * freq * t)) * env
        start = int(sr * onset)
        end = min(len(out), start + n)
        out[start:end] += tone[:end - start].astype(np.float32)
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.3).astype(np.float32)                      # gentle volume


class Ringer:
    """Loops the chime for a timer or alarm until stop() is called (for example, when you touch her)."""
    GAP = 1.1                      # seconds of silence between chimes

    def __init__(self, max_minutes=5):
        self.max_seconds = float(max_minutes or 0) * 60
        self._stop = threading.Event()
        self._active = False
        self._playing = False
        self._sd = None
        self._lock = threading.Lock()

    @property
    def active(self):
        return self._active

    def start(self):
        with self._lock:
            if self._active:
                return
            self._active = True
            self._stop.clear()
        threading.Thread(target=self._run, name="luna-ring", daemon=True).start()

    def stop(self):
        self._stop.set()
        if self._playing and self._sd is not None:
            try:
                self._sd.stop()                  # cut the chime that is playing right now
            except Exception:
                pass

    def _run(self):
        started = time.monotonic()
        try:
            import sounddevice as sd
            self._sd = sd
            chime = make_chime()
            while not self._stop.is_set():
                if self.max_seconds and time.monotonic() - started > self.max_seconds:
                    break                        # safety limit, see ring_max_minutes in the settings
                with AUDIO_LOCK:
                    if self._stop.is_set():
                        break
                    self._playing = True
                    try:
                        sd.play(chime, CHIME_RATE)
                        sd.wait()
                    finally:
                        self._playing = False
                self._stop.wait(self.GAP)
        except Exception:
            log.exception("ringing failed")
        finally:
            self._active = False


# ======================================================================= speech
# Luna's default voice is Kokoro-82M (Apache-2.0, free to use, runs offline on the CPU).
# Download the voice files once with:  python tools/get_voice.py
KOKORO_MODEL = "kokoro-v1.0.onnx"
KOKORO_VOICES = "voices-v1.0.bin"


def load_kokoro():
    """Load the Kokoro voice. Raises FileNotFoundError until tools/get_voice.py has been run."""
    from kokoro_onnx import Kokoro
    model = os.path.join(C.MODEL_DIR, KOKORO_MODEL)
    voices = os.path.join(C.MODEL_DIR, KOKORO_VOICES)
    if not (os.path.exists(model) and os.path.exists(voices)):
        raise FileNotFoundError(f"voice files missing in {C.MODEL_DIR} (run: python tools/get_voice.py)")
    return Kokoro(model, voices)


def pitch_shift(samples, factor):
    """Higher, brighter voice: plays the audio `factor` times faster, so pitch and speed both go up.
    1.0 leaves it alone; about 1.08 to 1.15 sounds bright and cute."""
    import numpy as np
    n = max(1, int(len(samples) / factor))
    idx = np.linspace(0, len(samples) - 1, n)
    return np.interp(idx, np.arange(len(samples)), samples).astype("float32")


class TTS(QObject):
    started = Signal(str)      # mood of the line being spoken
    finished = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.enabled = bool(cfg.get("speak_replies", True))
        self._q = queue.Queue()
        self._busy = False
        self._last_end = 0.0
        self._kokoro = None
        self._kokoro_failed = False
        self._pyttsx3_failed = False
        self._thread = threading.Thread(target=self._run, name="luna-tts", daemon=True)
        self._thread.start()

    @property
    def busy(self):
        return self._busy or (time.monotonic() - self._last_end) < 0.6 or not self._q.empty()

    def say(self, text, mood="neutral"):
        if not text:
            return
        if not self.enabled:
            self.started.emit(mood)
            QTimer.singleShot(int(max(1500, len(text) * 55)), self.finished.emit)
            return
        self._q.put((text, mood))

    def shutdown(self):
        self._q.put(None)

    def _run(self):
        if self.cfg.get("tts_engine", "kokoro") == "kokoro":
            self._ensure_kokoro()          # load the model now, so the first reply isn't slow
        while True:
            item = self._q.get()
            if item is None:
                return
            text, mood = item
            self._busy = True
            self.started.emit(mood)
            try:
                self._speak(text)
            except Exception:
                log.exception("speech failed")
                time.sleep(min(3.0, len(text) * 0.05))      # keep the animation about right
            self._busy = False
            self._last_end = time.monotonic()
            if self._q.empty():
                self.finished.emit()

    def retry_kokoro(self):
        """Call after the voice files have been downloaded: the next reply will load Kokoro."""
        self._kokoro_failed = False
        self._kokoro = None

    def _ensure_kokoro(self):
        if self._kokoro is None and not self._kokoro_failed:
            try:
                self._kokoro = load_kokoro()
                log.info("voice: Kokoro '%s' is ready", self.cfg.get("kokoro_voice", "af_heart"))
            except Exception as ex:
                self._kokoro_failed = True
                log.warning("voice: Kokoro is not available (%s). Using the system voice.", ex)
        return self._kokoro

    def _speak(self, text):
        if self.cfg.get("tts_engine", "kokoro") == "kokoro" and self._ensure_kokoro() is not None:
            try:
                self._speak_kokoro(text)
                return
            except Exception:
                log.exception("Kokoro failed on this reply; using the system voice for it")
        if sys.platform == "darwin":
            subprocess.run(["say", "-r", str(int(self.cfg.get("speech_rate", 185))), text], check=False)
            return
        if not self._pyttsx3_failed:
            try:
                self._speak_pyttsx3(text)
                return
            except Exception:
                log.exception("pyttsx3 unavailable, using fallback voice")
                self._pyttsx3_failed = True
        if sys.platform.startswith("win"):
            safe = text.replace("'", "''")
            subprocess.run(["powershell", "-NoProfile", "-Command",
                            "Add-Type -AssemblyName System.Speech; "
                            f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{safe}')"],
                           check=False, creationflags=0x08000000)
        else:
            for exe in ("espeak-ng", "espeak", "spd-say"):
                try:
                    subprocess.run([exe, text], check=False)
                    return
                except FileNotFoundError:
                    continue
            raise RuntimeError("no text-to-speech engine found")

    def _speak_kokoro(self, text):
        import sounddevice as sd
        samples, rate = self._kokoro.create(
            text,
            voice=self.cfg.get("kokoro_voice", "af_heart"),
            speed=float(self.cfg.get("kokoro_speed", 1.0)),
            lang=self.cfg.get("kokoro_lang", "en-us"),
        )
        pitch = float(self.cfg.get("kokoro_pitch", 1.0))
        if pitch > 0.5 and abs(pitch - 1.0) > 0.01:
            samples = pitch_shift(samples, pitch)
        with AUDIO_LOCK:
            sd.play(samples, rate)
            sd.wait()

    def _speak_pyttsx3(self, text):
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", int(self.cfg.get("speech_rate", 185)))
        want = (self.cfg.get("voice_name") or "").lower()
        voices = engine.getProperty("voices") or []
        pick = None
        if want:
            pick = next((v for v in voices if want in (v.name or "").lower()), None)
        if pick is None:
            prefs = ("zira", "aria", "jenny", "samantha", "female", "hazel", "susan", "eva", "victoria", "karen")
            pick = next((v for v in voices if any(k in (v.name or "").lower() for k in prefs)), None)
        if pick is not None:
            engine.setProperty("voice", pick.id)
        engine.say(text)
        engine.runAndWait()
        try:
            engine.stop()
        except Exception:
            pass
