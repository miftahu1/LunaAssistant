"""Downloads Luna's free voice (Kokoro-82M, Apache-2.0) into ~/.luna/models. No Qt here.

The app calls this on first run (with a progress callback), and tools/get_voice.py calls it
from a terminal. Files are written as *.part first, so a half-finished download never looks
complete.
"""
import os
import urllib.request

import config as C

BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
FILES = ["kokoro-v1.0.onnx", "voices-v1.0.bin"]
MIN_SIZE = 1_000_000          # anything smaller is a broken or partial file


def file_path(name):
    return os.path.join(C.MODEL_DIR, name)


def voice_ready():
    return all(os.path.exists(file_path(f)) and os.path.getsize(file_path(f)) > MIN_SIZE for f in FILES)


def _fetch(name, progress=None):
    os.makedirs(C.MODEL_DIR, exist_ok=True)
    path = file_path(name)
    if os.path.exists(path) and os.path.getsize(path) > MIN_SIZE:
        if progress:
            progress(name, 100)
        return
    part = path + ".part"
    try:
        with urllib.request.urlopen(BASE + name, timeout=60) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(name, min(100, done * 100 // total))
        if total and done < total:
            raise IOError(f"download of {name} stopped early")
        os.replace(part, path)
    except BaseException:
        if os.path.exists(part):
            os.remove(part)
        raise


def download_voice(progress=None):
    """Download any missing voice files. progress(file_name, percent) is optional.
    Raises an exception if the download fails."""
    for name in FILES:
        _fetch(name, progress)
