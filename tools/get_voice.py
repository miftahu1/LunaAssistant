"""Download Luna's free voice (Kokoro-82M, Apache-2.0) into ~/.luna/models.

Run this from the Luna folder (optional: the app also downloads it on first run):

    python tools/get_voice.py

It downloads about 340 MB. Files that are already complete are skipped, so it is safe to re-run.
Then install the engine package:  pip install kokoro-onnx
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config as C  # noqa: E402
import voice_setup  # noqa: E402


def show(name, pct):
    print(f"\r{name}: {pct:3d}%", end="", flush=True)
    if pct == 100:
        print()


def main():
    if voice_setup.voice_ready():
        print("The voice is already downloaded.")
        return 0
    try:
        voice_setup.download_voice(show)
    except Exception as ex:
        print(f"\nDownload failed: {ex}")
        print("Check your internet connection and run this again.")
        return 1
    print(f"Done. Voice files are in {C.MODEL_DIR}")
    print("Now install the engine with:  pip install kokoro-onnx")
    return 0


if __name__ == "__main__":
    sys.exit(main())
