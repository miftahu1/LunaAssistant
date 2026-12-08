"""The chime, the ringer, timers that ring, repeating reminders and focus sessions."""
import os, sys, tempfile, time, types
TMP = tempfile.mkdtemp()
os.environ["HOME"] = TMP
os.environ["USERPROFILE"] = TMP
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

qtcore = types.ModuleType("PySide6.QtCore")
class _QObject:
    def __init__(self, *a, **k): pass
class _Signal:
    def __init__(self, *a): pass
    def emit(self, *a): pass
    def connect(self, *a): pass
class _QTimer:
    @staticmethod
    def singleShot(ms, fn): pass
qtcore.QObject, qtcore.Signal, qtcore.QTimer = _QObject, _Signal, _QTimer
pyside = types.ModuleType("PySide6"); pyside.QtCore = qtcore
sys.modules.update({"PySide6": pyside, "PySide6.QtCore": qtcore})

# a fake sound card that records what would have been played
import numpy as np                                      # noqa: E402
played, stops = [], []
sd = types.ModuleType("sounddevice")
sd.play = lambda samples, rate: played.append((len(samples), rate))
sd.wait = lambda: time.sleep(0.01)
sd.stop = lambda: stops.append(1)
sys.modules["sounddevice"] = sd

import config as C                                      # noqa: E402
import commands as new                                  # noqa: E402
import web_info                                         # noqa: E402
import voice as V                                       # noqa: E402

web_info._get_json = lambda url, timeout=8: (_ for _ in ()).throw(OSError("offline in tests"))
fails = []
def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)

# ---------- the chime
ch = V.make_chime()
check(ch.dtype == np.float32 and len(ch) > 44100 * 2, f"chime is about 2.4 s of audio ({len(ch)} samples)")
check(bool(np.all(np.isfinite(ch))) and 0.25 <= float(np.max(np.abs(ch))) <= 0.31, "chime has a gentle, safe peak level")
seg = ch[:4410]                                         # the first note (C6 = 1046.5 Hz)
spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
peak_hz = np.fft.rfftfreq(len(seg), 1 / 44100)[int(np.argmax(spec))]
check(abs(peak_hz - 1046.5) < 40, f"first note is C6 (dominant {peak_hz:.0f} Hz)")
check(float(np.abs(ch[-200:]).max()) < float(np.abs(ch).max()) * 0.2, "chime fades out at the end")

# ---------- the ringer: loops until stopped
played.clear(); stops.clear()
ringer = V.Ringer(max_minutes=0)
check(not ringer.active, "ringer starts silent")
ringer.start()
time.sleep(0.3)
check(ringer.active and len(played) >= 1, "ringer plays the chime")
check(played[0][1] == V.CHIME_RATE, "chime plays at 44.1 kHz")
ringer.stop()
for _ in range(40):
    if not ringer.active:
        break
    time.sleep(0.05)
check(not ringer.active, "touching her stops the ringer")
n = len(played)
time.sleep(1.3)
check(len(played) == n, "nothing plays after the ringer is stopped")

# the ringer also stops by itself after the safety limit
played.clear()
short = V.Ringer(max_minutes=0.001)                     # 0.06 seconds
short.start()
for _ in range(60):
    if not short.active:
        break
    time.sleep(0.05)
check(not short.active, "ringer stops itself after ring_max_minutes")

# ---------- timers ring (and do not just speak)
rings, speaks = [], []
b = new.Brain(dict(C.DEFAULTS, weather_city=""), notify=speaks.append, ring=rings.append,
              stop_ring=lambda: stops.append("stop"), is_ringing=lambda: False)
b.handle("set a timer for 1 second")
time.sleep(1.4)
check(rings == ["Your 1 second timer is done!"], f"a finished timer rings ({rings})")
check(speaks == [], "a finished timer does not also use the speaking path")

# a repeating reminder speaks each time and can be stopped
speaks.clear()
r = b.handle("remind me every 1 second to drink water")
check(r.say.startswith("Okay, I'll remind you to drink water every 1 second"), "repeat reminder confirmed")
time.sleep(2.4)
check(len(speaks) >= 2 and all(s == "Reminder: drink water!" for s in speaks), f"reminder repeats ({len(speaks)} times)")
r = b.handle("stop reminding me")
check(r.say.startswith("Cancelled your reminders"), "reminders can be cancelled")
n = len(speaks)
time.sleep(1.5)
check(len(speaks) == n, "no reminders after cancelling")

# a focus session: work, then a break that rings, then cancel
rings.clear()
r = b.handle("start a 1 second focus session")
check(r.say.startswith("Focus session started: 1 second of work"), "focus session starts")
time.sleep(1.4)
check(len(rings) == 1 and rings[0].startswith("Time for a break"), f"focus session rings for the break ({rings})")
r = b.handle("stop the focus session")
check(r.say.startswith("Cancelled your") and "focus session" in r.say, "focus session can be stopped")

# stopping the alarm while it rings
stops.clear()
ringing = {"on": True}
b2 = new.Brain(dict(C.DEFAULTS, weather_city=""), notify=lambda m: None, ring=lambda m: None,
               stop_ring=lambda: stops.append("stop"), is_ringing=lambda: ringing["on"])
r = b2.handle("stop the alarm")
check(r.say == "Okay, I've stopped the alarm." and stops == ["stop"], "saying stop the alarm silences the ringing")

print("\nFAILED: " + str(fails) if fails else "\nALL RINGING AND FEATURE CHECKS PASSED")
sys.exit(1 if fails else 0)
