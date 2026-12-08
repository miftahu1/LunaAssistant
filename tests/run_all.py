"""Runs every test_*.py in this folder and exits non-zero if any of them fails.

    python tests/run_all.py

The tests need only Python, numpy and psutil (see requirements.txt). They never touch
your real ~/.luna folder, and they don't open windows or use the internet.
"""
import glob
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    failed = []
    for path in sorted(glob.glob(os.path.join(HERE, "test_*.py"))):
        name = os.path.basename(path)
        result = subprocess.run([sys.executable, path], capture_output=True, text=True)
        status = "ok  " if result.returncode == 0 else "FAIL"
        print(f"{status}  {name}")
        if result.returncode != 0:
            failed.append(name)
            print(result.stdout[-2000:])
            print(result.stderr[-2000:])
    print("\nall test files passed" if not failed else f"\nfailed: {', '.join(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
