"""Align a storyboard to the (tightened) recording: scene boundaries + element cue times."""
import copy
from difflib import SequenceMatcher

from cm_common import tokens, scene_text

LEAD = {"pointer": 0.04, "cutaway": 0.0, "text": 0.15, "default": 0.12}


def transcript_tokens(words):
    T, times = [], []
    for w in words:
        tk = tokens(w["w"])
        if not tk:
            continue
        span = max(w["end"] - w["start"], 0.01)
        for i, t in enumerate(tk):
            T.append(t)
            times.append((w["start"] + span * i / len(tk), w["start"] + span * (i + 1) / len(tk)))
    return T, times


def align(sb, words, total_duration=None, log=print):
    sb = copy.deepcopy(sb)
    S, ranges = [], []
    for sc in sb["scenes"]:
        tk = tokens(scene_text(sc))
        ranges.append((len(S), len(S) + len(tk)))
        S.extend(tk)
    T, times = transcript_tokens(words)
    if not T:
        raise SystemExit("transcript is empty - nothing to align")
    total = total_duration or (words[-1]["end"] + 0.3)

    sm = SequenceMatcher(None, S, T, autojunk=False)
    m = [None] * len(S)
    matched = 0
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            m[a + k] = b + k
            matched += 1
    anchors = [i for i, v in enumerate(m) if v is not None]
    if not anchors:
        raise SystemExit("script and recording do not match at all (0 shared words)")
    # interpolate unmatched tokens
    for i in range(len(S)):
        if m[i] is not None:
            continue
        lo = max([a for a in anchors if a < i], default=None)
        hi = min([a for a in anchors if a > i], default=None)
        if lo is None:
            m[i] = max(0, m[hi] - (hi - i))
        elif hi is None:
            m[i] = min(len(T) - 1, m[lo] + (i - lo))
        else:
            m[i] = int(m[lo] + (i - lo) * (m[hi] - m[lo]) / (hi - lo))
    coverage = matched / max(len(S), 1)
    log("alignment: %d/%d script tokens matched the recording (%.0f%%)" % (matched, len(S), 100 * coverage))
    if coverage < 0.6:
        log("WARNING: low match - the recording may differ a lot from the script; cue times will be approximate")

    def tstart(i):
        return times[min(max(m[min(i, len(S) - 1)], 0), len(T) - 1)][0]

    unresolved = []
    for si, sc in enumerate(sb["scenes"]):
        a, b = ranges[si]
        t0 = tstart(a) if b > a else (sb["scenes"][si - 1]["t1"] if si else 0.0)
        sc["t0"] = 0.0 if si == 0 else max(0.0, t0 - 0.02)
        if si:
            sb["scenes"][si - 1]["t1"] = sc["t0"]
        sc["t1"] = total

        def find_cue(cue, nth=1, lo=a, hi=b):
            ct = tokens(cue)
            if not ct:
                return None
            found = 0
            for p in range(lo, max(lo, hi - len(ct) + 1)):
                if S[p:p + len(ct)] == ct:
                    found += 1
                    if found >= nth:
                        return p
            # fuzzy fallback: first token of the cue inside the scene
            for p in range(lo, hi):
                if S[p] == ct[0]:
                    return p
            return None

        prev_t = sc["t0"] + 0.15
        for el in sc.get("elements", []):
            typ = el.get("type", "text")
            lead = float(el.get("lead", LEAD.get(typ, LEAD["default"])))
            if "at" in el and isinstance(el["at"], (int, float)):
                el["t"] = sc["t0"] + float(el["at"])
            elif el.get("cue"):
                p = find_cue(el["cue"], int(el.get("nth", 1)))
                if p is None:
                    unresolved.append("scene %s element %s: cue %r not found in the narration" % (sc.get("id", si), el.get("id", typ), el["cue"]))
                    el["t"] = None
                else:
                    el["t"] = max(sc["t0"], tstart(p) - lead)
            else:
                el["t"] = None
            if el.get("remove"):
                p = find_cue(el["remove"])
                if p is not None:
                    el["t_remove"] = tstart(p)
            elif isinstance(el.get("remove_at"), (int, float)):
                el["t_remove"] = sc["t0"] + float(el["remove_at"])
            if typ == "cutaway":
                if el["t"] is None:
                    el["t"] = prev_t
                if el.get("until"):
                    p = find_cue(el["until"])
                    el["t_end"] = tstart(p) if p is not None else el["t"] + float(el.get("dur", 6))
                else:
                    el["t_end"] = el["t"] + float(el.get("dur", 6))
                if el["t_end"] <= el["t"] + 0.5:
                    el["t_end"] = el["t"] + float(el.get("dur", 6))
                marks = el.get("marks", [])
                for k, mk in enumerate(marks):
                    if mk.get("cue"):
                        p = find_cue(mk["cue"])
                        mk["t"] = (tstart(p) - 0.04) if p is not None else None
                    elif isinstance(mk.get("at_s"), (int, float)):
                        mk["t"] = el["t"] + mk["at_s"]
                    if mk.get("t") is None:
                        mk["t"] = el["t"] + 0.8 + k * 1.6
                    mk["t"] = min(max(mk["t"], el["t"] + 0.2), el["t_end"] - 0.2)
                    mk.setdefault("hold", 1.6)
            if el["t"] is not None:
                prev_t = el["t"]
        # camera keyframes: resolve their time (a move starts on/just before its cue, see SKILL.md "CAMERA RULE")
        for kf in sc.get("camera", []) or []:
            if isinstance(kf.get("at"), (int, float)):
                kf["t"] = sc["t0"] + float(kf["at"])
            elif kf.get("cue"):
                p = find_cue(kf["cue"], int(kf.get("nth", 1)))
                if p is None:
                    unresolved.append("scene %s camera move: cue %r not found in the narration" % (sc.get("id", si), kf["cue"]))
                    kf["t"] = None
                else:
                    kf["t"] = max(sc["t0"], tstart(p) - float(kf.get("lead", 0.3)))
            else:
                kf["t"] = None
    sb.setdefault("meta", {})["duration"] = total
    sb["meta"]["alignment_coverage"] = round(coverage, 3)
    for u in unresolved:
        log("WARNING: " + u)
    return sb, unresolved
