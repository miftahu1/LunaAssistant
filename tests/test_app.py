import os, sys, tempfile, importlib, io, urllib.error
TMP = tempfile.mkdtemp(); os.environ["HOME"] = TMP
os.environ["USERPROFILE"] = TMP
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
fails = []
def check(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: fails.append(label)

# 1) config: normal run uses the source folder; packaged run uses sys._MEIPASS
import config as C
check(os.path.isdir(os.path.join(C.APP_DIR, "assets", "sprites")), "dev run: sprites found from source folder")
sys.frozen = True; sys._MEIPASS = "/fake/bundle"
importlib.reload(C)
check(C.APP_DIR == "/fake/bundle" and C.SPRITE_DIR == os.path.join("/fake/bundle", "assets", "sprites"), "packaged run: uses _MEIPASS")
del sys.frozen; del sys._MEIPASS
importlib.reload(C)

# 2) autostart command: packaged exe runs itself; dev run runs the script with pythonw if present
import main as M
sys.frozen = True; sys.executable = r"C:\Program Files\Luna\Luna.exe"
check(M.autostart_command() == '"C:\\Program Files\\Luna\\Luna.exe"', "autostart in packaged app runs the exe, no script path")
del sys.frozen
sys.executable = "/usr/bin/python3"
cmd = M.autostart_command()
check(cmd.startswith('"') and "main.py" in cmd, f"autostart in dev run runs the script ({cmd})")
if not sys.platform.startswith("win"):
    check(M.autostart_enabled() is False, "autostart_enabled is False off Windows")

# 3) voice_setup: ready check, download with progress, partial files cleaned up
import voice_setup as VS
check(VS.voice_ready() is False, "voice not ready when files missing")
class FakeResp(io.BytesIO):
    def __init__(self, data):
        super().__init__(data); self.headers = {"Content-Length": str(len(data))}
    def __enter__(self): return self
    def __exit__(self, *a): return False
payloads = {"kokoro-v1.0.onnx": b"a" * 2_000_000, "voices-v1.0.bin": b"b" * 1_500_000}
urls = []
def fake_urlopen(url, timeout=60):
    urls.append(url)
    return FakeResp(payloads[url.rsplit("/", 1)[1]])
real_urlopen = VS.urllib.request.urlopen
VS.urllib.request.urlopen = fake_urlopen
seen = []
VS.download_voice(lambda name, pct: seen.append((name, pct)))
check(VS.voice_ready(), "voice ready after download")
check(any(p == 100 for n, p in seen if n == "kokoro-v1.0.onnx") and any(p == 100 for n, p in seen if n == "voices-v1.0.bin"), "progress reaches 100% for both files")
check(len(urls) == 2 and all(u.startswith("https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/") for u in urls), "downloads come from the official kokoro-onnx release")
check(not any(f.endswith(".part") for f in os.listdir(C.MODEL_DIR)), "no .part files left after success")

# downloading again does nothing (already there)
urls.clear(); VS.download_voice(); check(urls == [], "second run skips files already downloaded")

# failure: network error leaves no broken file behind
os.remove(os.path.join(C.MODEL_DIR, "voices-v1.0.bin"))
def broken_urlopen(url, timeout=60):
    raise urllib.error.URLError("no internet")
VS.urllib.request.urlopen = broken_urlopen
try:
    VS.download_voice(); check(False, "failure raises")
except urllib.error.URLError:
    check(True, "network failure raises an error the app can report")
check(not VS.voice_ready() and not os.path.exists(os.path.join(C.MODEL_DIR, "voices-v1.0.bin")), "failed download does not leave a fake voice file")
VS.urllib.request.urlopen = real_urlopen

# 4) short download (connection dropped) is rejected
class ShortResp(FakeResp):
    def __init__(self, data):
        super().__init__(data); self.headers = {"Content-Length": str(len(data) + 10)}
VS.urllib.request.urlopen = lambda url, timeout=60: ShortResp(b"c" * 2_000_000)
try:
    VS._fetch("voices-v1.0.bin"); check(False, "short download rejected")
except IOError:
    check(True, "short download is rejected")
VS.urllib.request.urlopen = real_urlopen

print("\nALL APP CHECKS PASSED" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
