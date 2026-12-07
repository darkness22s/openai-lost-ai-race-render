"""content-machine bootstrap - runs on any OS with a plain Python 3.9+ (no PowerShell/winget/brew needed).

Creates ~/.content-machine/venv, installs faster-whisper + Pillow + numpy, and makes sure an ffmpeg exists
(system ffmpeg if present, otherwise the pip package imageio-ffmpeg that bundles one). Idempotent.
    python setup.py
"""
import os, shutil, subprocess, sys, venv

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
HOME = os.path.join(os.path.expanduser("~"), ".content-machine")
VENV = os.path.join(HOME, "venv")
PY = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" else os.path.join(VENV, "bin", "python")


def run(cmd):
    subprocess.run(cmd, check=True)


def main():
    if sys.version_info < (3, 9):
        sys.exit("content-machine needs Python 3.9+ (3.12 recommended).")
    if not os.path.exists(PY):
        os.makedirs(HOME, exist_ok=True)
        print("creating", VENV)
        venv.create(VENV, with_pip=True)
    run([PY, "-m", "pip", "install", "--quiet", "--upgrade", "pip"])
    run([PY, "-m", "pip", "install", "--quiet", "faster-whisper", "pillow", "numpy"])
    # ffmpeg: system install if there is one, else the pip-bundled binary
    from cm_common import find_ffmpeg
    ff = find_ffmpeg()
    ok = False
    try:
        ok = subprocess.run([ff, "-version"], capture_output=True).returncode == 0
    except Exception:
        ok = False
    if not ok:
        print("no ffmpeg found - installing the pip-bundled one (imageio-ffmpeg)")
        run([PY, "-m", "pip", "install", "--quiet", "imageio-ffmpeg"])
    run([PY, "-c", "import faster_whisper, PIL, numpy; print('content-machine runtime OK (faster-whisper %s)' % faster_whisper.__version__)"])
    print("python:", PY)


if __name__ == "__main__":
    main()
