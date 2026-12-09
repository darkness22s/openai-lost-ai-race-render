"""storyboard.json -> script.md (what the creator records, with cut marks) + assets_needed.md"""
import os

from cm_common import split_sentences, scene_text, storyboard_words, PACE_WPM, tokens


def describe(el):
    t = el.get("type", "text")
    c = el.get("color", "")
    col = (" (%s)" % c) if c else ""
    if t == "text":
        return 'writes "%s"%s' % (str(el.get("text", "")).replace("\n", " / "), col)
    if t in ("arrow", "line", "curve"):
        return "draws %s%s" % ("an arrow" if t == "arrow" else t, col)
    if t == "pointer":
        return "RED ARROW pops in (%.1fs)" % float(el.get("hold", 1.4))
    if t == "cutaway":
        return "CUT TO full-frame evidence: %s" % el.get("asset")
    if t == "chip":
        return 'logo chip "%s"' % el.get("text", "")
    if t == "image":
        return "pastes image %s" % el.get("asset")
    if t == "icon":
        return "sketches %s icon" % el.get("name", "")
    if t == "box" and el.get("label"):
        return 'box "%s"%s' % (el["label"], col)
    if t == "stack":
        return "stack: %s" % " / ".join(map(str, el.get("rows", [])))
    return "draws %s%s" % (t, col)


def write_script(sb, outdir, log=print):
    meta = sb.get("meta", {})
    words = storyboard_words(sb)
    mins = words / PACE_WPM
    L = []
    L.append("# %s - recording script" % meta.get("title", "Untitled"))
    L.append("")
    L.append("**Length:** %d words ≈ %.1f min at %d wpm  ·  **Scenes:** %d" % (words, mins, PACE_WPM, len(sb["scenes"])))
    L.append("")
    L.append("## How to record")
    L.append("- Read straight through, level and conversational, about **185 words per minute** (fast and tight; not 'hyped').")
    L.append("- `[CUT]` = a place where you may breathe/pause. **Every pause is auto-trimmed** (sentence ends keep ~0.2 s), so don't rush for fear of silence.")
    L.append("- `[BLACK CUT]` = the picture hard-cuts to a fresh canvas here. Pause ~1 s so the edit has room; it is trimmed automatically.")
    L.append("- **Flubbed a sentence? Stop, breathe, and re-say that sentence from its first word.** The tool keeps the last good take.")
    L.append("- Say the words exactly as written (names, numbers, the phrase right after a cue). Small ad-libs are fine.")
    L.append("- Do not say hello, your channel name, or 'like and subscribe'. The video starts on sentence one and ends on the last line.")
    L.append("")
    L.append("---")
    t_acc = 0.0
    for i, sc in enumerate(sb["scenes"]):
        sents = split_sentences(scene_text(sc))
        w = sum(len(s.split()) for s in sents)
        secs = w / PACE_WPM * 60
        head = "## %d. %s" % (i + 1, sc.get("chapter", sc.get("id", "")))
        L.append("%s  _(≈ %d s, starts ≈ %d:%02d)_" % (head, round(secs), int(t_acc // 60), int(t_acc % 60)))
        if sc.get("sponsor"):
            L.append("_SPONSOR SEGMENT - read it in the same voice; keep the link line._")
        if i and sc.get("canvas", "continue") == "new":
            L.append("`[BLACK CUT]`")
        L.append("")
        for s in sents:
            L.append(s)
            L.append("`[CUT]`")
        L.append("")
        els = [e for e in sc.get("elements", []) if e.get("cue")]
        if els:
            L.append("<details><summary>On-screen plan for this scene</summary>")
            L.append("")
            for e in els:
                L.append('- on "%s" → %s' % (e["cue"], describe(e)))
            L.append("")
            L.append("</details>")
            L.append("")
        t_acc += secs
    path = os.path.join(outdir, "script.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    log("wrote %s" % path)
    return path


def write_assets(sb, outdir, base_dir, log=print):
    assets = sb.get("assets") or {}
    notes = sb.get("asset_notes") or {}
    used = {}
    for sc in sb["scenes"]:
        for e in sc.get("elements", []):
            a = e.get("asset")
            if a:
                used.setdefault(a, []).append((sc.get("id"), e.get("type"), e.get("cue", "")))
    L = ["# Assets to capture / provide", "",
         "Save each file at the path shown (relative to the storyboard folder). PNG/JPG screenshots; for footage, export a still frame.",
         "Cutaways are shown full-frame (≈ 90% of the screen); capture them at 1920x1080 or larger, crop tight to the relevant table/chart.", ""]
    if not used:
        L.append("_No external assets are needed for this video._")
    for a, uses in used.items():
        path = assets.get(a, "assets/%s.png" % a)
        full = path if os.path.isabs(path) else os.path.join(base_dir, path)
        status = "OK (found)" if os.path.exists(full) else "MISSING"
        L.append("## `%s` - %s" % (a, status))
        L.append("- save as: `%s`" % path)
        if notes.get(a):
            L.append("- what to capture: %s" % notes[a])
        for sid, typ, cue in uses:
            L.append('- used in scene %s as %s at "%s"' % (sid, typ, cue))
        L.append("")
    p = os.path.join(outdir, "assets_needed.md")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    log("wrote %s" % p)
    return p
