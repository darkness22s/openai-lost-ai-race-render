"""content-machine CLI.

  cm.py script   storyboard.json                      -> script.md + assets_needed.md   (what the creator records / captures)
  cm.py lint     storyboard.json                      -> layout / cue problems
  cm.py preview  storyboard.json [--out dir]          -> PNG of the final state of every scene (check layout BEFORE recording)
  cm.py audio    recording.ext storyboard.json        -> voice_final.wav + words_tight.json + edit_report.md
  cm.py align    storyboard.json words_tight.json     -> storyboard.timed.json
  cm.py render   storyboard.timed.json --audio a.wav  -> video.mp4
  cm.py make     recording.ext storyboard.json        -> audio + align + render in one go
"""
import argparse, os, sys, time

# Windows consoles default to cp1252 and crash on symbols like ≈; never let printing kill a run.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(errors="replace")
    except Exception:
        pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cm_common import load_json, save_json, tokens, scene_text  # noqa: E402


def parse_size(s):
    w, h = s.lower().split("x")
    return int(w), int(h)


def write_chapters(timed, path):
    """YouTube chapter list from aligned scenes (consecutive scenes with the same chapter name are merged)."""
    rows = []
    for sc in timed["scenes"]:
        name = sc.get("chapter") or sc.get("id")
        if rows and rows[-1][1] == name:
            continue
        rows.append((sc.get("t0", 0.0), name))
    lines = []
    for i, (t, name) in enumerate(rows):
        t = 0.0 if i == 0 else t
        lines.append("%d:%02d %s" % (int(t // 60), int(t % 60), name))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return path


def check_cues(sb):
    bad = []
    for sc in sb["scenes"]:
        tk = tokens(scene_text(sc))
        text = " ".join(tk)
        for el in sc.get("elements", []):
            for key in ("cue", "remove", "until"):
                cue = el.get(key)
                if cue and " ".join(tokens(cue)) not in text:
                    bad.append("scene %s: %s %r (%s) is not a phrase in this scene's narration" % (
                        sc.get("id"), key, cue, el.get("id", el.get("type"))))
            for mk in el.get("marks", []):
                if mk.get("cue") and " ".join(tokens(mk["cue"])) not in text:
                    bad.append("scene %s: mark cue %r is not a phrase in this scene's narration" % (sc.get("id"), mk["cue"]))
    return bad + check_pacing(sb)


def check_pacing(sb, max_gap_words=28, min_per_min=6.0):
    """Reference channel: a new visual event every 3.5-5 s (median); never > ~9 s of narration with nothing changing."""
    out = []
    total_words = total_events = 0
    for sc in sb["scenes"]:
        tk = tokens(scene_text(sc))
        n = len(tk)
        pos = []
        for el in sc.get("elements", []):
            cues = [el.get("cue")] + [m.get("cue") for m in el.get("marks", [])]
            for cue in cues:
                ct = tokens(cue or "")
                if not ct:
                    continue
                for p in range(0, max(1, n - len(ct) + 1)):
                    if tk[p:p + len(ct)] == ct:
                        pos.append(p)
                        break
        pos = sorted(set(pos))
        total_words += n
        total_events += len(pos)
        marks = [0] + pos + [n]
        for a, b in zip(marks, marks[1:]):
            if b - a > max_gap_words:
                out.append("pacing: scene %s has ~%d words (~%.0fs) with no visual event between word %d and %d - add a cue" % (
                    sc.get("id"), b - a, (b - a) / 185 * 60, a, b))
    if total_words:
        per_min = total_events / (total_words / 185.0)
        if per_min < min_per_min:
            out.append("pacing: only %.1f visual events/min (reference channel ≈ 8-12/min)" % per_min)
    return out


def main():
    ap = argparse.ArgumentParser(prog="cm.py")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("script"); p.add_argument("storyboard"); p.add_argument("--out")
    p = sub.add_parser("lint"); p.add_argument("storyboard")
    p = sub.add_parser("audit"); p.add_argument("storyboard"); p.add_argument("--audio"); p.add_argument("--words")
    p = sub.add_parser("preview"); p.add_argument("storyboard"); p.add_argument("--out"); p.add_argument("--size", default="1280x720")
    for name in ("audio", "make"):
        p = sub.add_parser(name)
        p.add_argument("recording"); p.add_argument("storyboard"); p.add_argument("--out")
        p.add_argument("--model", default="small.en")
        p.add_argument("--no-retakes", action="store_true")
        p.add_argument("--gap-sentence", type=float, default=0.22)
        p.add_argument("--gap-inner", type=float, default=0.08)
        p.add_argument("--min-silence", type=float, default=0.20)
        if name == "make":
            p.add_argument("--size", default="1280x720"); p.add_argument("--fps", type=int, default=30)
            p.add_argument("--ss", type=float, default=2); p.add_argument("--procs", type=int)
    p = sub.add_parser("align"); p.add_argument("storyboard"); p.add_argument("words"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("storyboard"); p.add_argument("--audio"); p.add_argument("--out")
    p.add_argument("--size", default="1280x720"); p.add_argument("--fps", type=int, default=30)
    p.add_argument("--ss", type=float, default=2); p.add_argument("--procs", type=int)
    a = ap.parse_args()

    sbp = os.path.abspath(a.storyboard)
    base = os.path.dirname(sbp)
    sb = load_json(sbp)
    t0 = time.time()

    if a.cmd == "script":
        from cm_script import write_script, write_assets
        out = a.out or base
        os.makedirs(out, exist_ok=True)
        write_script(sb, out)
        write_assets(sb, out, base)
        for m in check_cues(sb):
            print("WARNING:", m)

    elif a.cmd == "lint":
        from cm_render import lint
        issues = check_cues(sb) + lint(sb, base)
        print("\n".join(issues) if issues else "lint: no problems found")
        sys.exit(1 if issues else 0)

    elif a.cmd == "audit":
        from cm_audit import audit
        txt, fails = audit(sb, a.audio, a.words, base).text()
        print(txt)
        sys.exit(1 if fails else 0)

    elif a.cmd == "preview":
        from cm_render import preview
        out = a.out or os.path.join(base, "preview")
        for p_ in preview(sb, base, out, parse_size(a.size)):
            print(p_)

    elif a.cmd in ("audio", "make"):
        from cm_audio import process
        out = a.out or os.path.join(base, "work")
        final, words_path, rep = process(os.path.abspath(a.recording), sb, out, a.model, a.gap_sentence, a.gap_inner,
                                         a.min_silence, retakes=not a.no_retakes)
        if a.cmd == "make":
            from cm_align import align
            from cm_render import render_video
            wd = load_json(words_path)
            timed, unresolved = align(sb, wd["words"], wd["duration"] + 0.3)
            tp = os.path.join(out, "storyboard.timed.json")
            save_json(timed, tp)
            write_chapters(timed, os.path.join(base, "chapters.txt"))
            vid = os.path.join(base, (sb.get("meta", {}).get("slug") or "video") + ".mp4")
            render_video(timed, base, final, vid, parse_size(a.size), a.fps, a.ss, a.procs)
            from cm_audit import audit
            txt, _f = audit(timed, final, words_path, base).text()
            print("\n--- style audit vs the 10 reference videos ---\n" + txt)
            print("DONE:", vid)

    elif a.cmd == "align":
        from cm_align import align
        wd = load_json(a.words)
        timed, unresolved = align(sb, wd["words"], wd.get("duration", wd["words"][-1]["end"]) + 0.3)
        out = a.out or os.path.join(base, "storyboard.timed.json")
        save_json(timed, out)
        write_chapters(timed, os.path.join(base, "chapters.txt"))
        print("wrote", out)

    elif a.cmd == "render":
        from cm_render import render_video
        out = a.out or os.path.splitext(sbp)[0] + ".mp4"
        render_video(sb, base, a.audio, out, parse_size(a.size), a.fps, a.ss, a.procs)

    print("(%.1fs)" % (time.time() - t0))


if __name__ == "__main__":
    main()
