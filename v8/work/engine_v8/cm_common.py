"""Shared helpers for the content-machine pipeline."""
import json, os, re, shutil, glob, subprocess, sys

PACE_WPM = 185


def find_ffmpeg(name="ffmpeg"):
    """ffmpeg lookup that works on any OS: PATH -> env CM_FFMPEG -> common installs -> pip-bundled (imageio-ffmpeg)."""
    env = os.environ.get("CM_FFMPEG")
    if env and os.path.exists(env):
        return env
    p = shutil.which(name)
    if p:
        return p
    if os.name == "nt":
        pats = [os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\**\bin\%s.exe" % name),
                os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\%s.exe" % name)]
    else:
        pats = ["/opt/homebrew/bin/" + name, "/usr/local/bin/" + name, "/usr/bin/" + name]
    for pat in pats:
        hits = glob.glob(pat, recursive=True)
        if hits:
            return hits[0]
    try:  # ffmpeg shipped inside the pip package imageio-ffmpeg (installed by setup.py when nothing else is found)
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return name


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(obj, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def tokens(text):
    """Lowercase alphanumeric tokens; apostrophes dropped (don't -> dont)."""
    text = text.lower().replace("’", "'").replace("'", "")
    return re.findall(r"[a-z0-9]+", text)


MARKER_RE = re.compile(r"\[(?:CUT|BEAT|BLACK CUT|PAUSE|RETAKE-OK)\]", re.I)


def clean_narration(text):
    """Remove recording markers from narration text."""
    return re.sub(r"\s+", " ", MARKER_RE.sub(" ", text)).strip()


def split_sentences(text):
    parts = re.split(r"(?<=[.?!])\s+", clean_narration(text))
    return [p for p in parts if tokens(p)]


def scene_text(scene):
    return clean_narration(scene.get("text", ""))


def storyboard_words(sb):
    return sum(len(scene_text(s).split()) for s in sb.get("scenes", []))
