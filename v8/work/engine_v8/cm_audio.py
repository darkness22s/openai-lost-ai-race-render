"""Recording -> tight, loudness-matched voice track + word timestamps (+ retake removal).

Pipeline: decode -> Whisper (word timestamps) -> choose the last good take of every scripted sentence and cut the
retakes/false starts -> compress silences (sentence ends ~0.22 s, inside sentences ~0.08 s) -> EQ/compress/loudnorm.
"""
import bisect, json, os, re, subprocess, sys, wave
from difflib import SequenceMatcher

import numpy as np

from cm_common import find_ffmpeg, load_json, save_json, tokens, split_sentences, scene_text

SR = 48000
FR = 0.01  # analysis frame seconds


def decode(path, sr):
    ff = find_ffmpeg()
    raw = subprocess.run([ff, "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def run_whisper(audio16, model_name, log):
    from faster_whisper import WhisperModel
    try:
        model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
    except Exception:  # model not cached yet -> download once
        log("downloading Whisper model %r (one time)..." % model_name)
        model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segs, info = model.transcribe(audio16, word_timestamps=True, vad_filter=False, beam_size=1,
                                  condition_on_previous_text=False)
    words = []
    for s in segs:
        for w in s.words or []:
            words.append({"w": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)})
    return words


# --------------------------------------------------------------- take selection
def word_tokens(words):
    T, tw = [], []
    for wi, w in enumerate(words):
        for tk in tokens(w["w"]):
            T.append(tk)
            tw.append(wi)
    return T, tw


def candidates(sent_tokens, T, min_ratio=0.55):
    n = len(sent_tokens)
    head = set(sent_tokens[:3])
    cands = []
    seen = set()
    lens = sorted({max(1, int(round(n * f))) for f in (0.8, 1.0, 1.2)})
    for p in range(len(T)):
        if T[p] not in head:
            continue
        for L in lens:
            win = T[p:p + L]
            if not win:
                continue
            sm = SequenceMatcher(None, sent_tokens, win, autojunk=False)
            r = sm.ratio()
            if r < min_ratio:
                continue
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            if not blocks:
                continue
            s0 = p + blocks[0].b
            e0 = p + blocks[-1].b + blocks[-1].size - 1
            key = (s0, e0)
            if key in seen:
                continue
            seen.add(key)
            cands.append({"ratio": r, "s": s0, "e": e0})
    # keep the best per neighbourhood
    cands.sort(key=lambda c: (-c["ratio"], c["s"]))
    kept = []
    for c in cands:
        if all(abs(c["s"] - k["s"]) > max(3, n // 2) for k in kept):
            kept.append(c)
    kept.sort(key=lambda c: c["s"])
    return kept[:10]


def choose_takes(sentences, T, log):
    """DP: pick one window per sentence, in order, maximising match quality (ties -> later take)."""
    C = [candidates(tokens(s), T) for s in sentences]
    SKIP = -1
    # state per sentence: list of (score, prev_state_idx, last_end, cand_idx)
    layers = []
    for i, cl in enumerate(C):
        states = []
        prevs = layers[-1] if layers else [(0.0, None, -1, None)]
        options = list(range(len(cl))) + [SKIP]
        for ci in options:
            best = None
            for pi, (psc, _, pend, _) in enumerate(prevs):
                if ci == SKIP:
                    sc = psc - 0.6
                    end = pend
                else:
                    c = cl[ci]
                    if c["s"] <= pend:
                        continue
                    sc = psc + c["ratio"] + c["s"] * 1e-6
                    end = c["e"]
                if best is None or sc > best[0]:
                    best = (sc, pi, end, ci)
            if best is not None:
                states.append(best)
        if not states:
            states = [(prevs[0][0] - 0.6, 0, prevs[0][2], SKIP)]
        layers.append(states)
    # backtrack
    k = max(range(len(layers[-1])), key=lambda j: layers[-1][j][0])
    chosen = [None] * len(sentences)
    for i in range(len(layers) - 1, -1, -1):
        sc, pi, end, ci = layers[i][k]
        if ci is not None and ci != SKIP:
            chosen[i] = C[i][ci]
        k = pi if pi is not None else 0
    missing = [i for i, c in enumerate(chosen) if c is None]
    return chosen, C, missing


# --------------------------------------------------------------- main
def process(recording, storyboard, outdir, model="small.en", gap_sentence=0.22, gap_inner=0.08, min_silence=0.20,
            retakes=True, log=print):
    os.makedirs(outdir, exist_ok=True)
    log("decoding %s" % recording)
    a16 = decode(recording, 16000)
    a48 = decode(recording, SR)
    raw_dur = len(a16) / 16000.0

    cache = os.path.join(outdir, "words_raw.json")
    stamp = "%d:%d:%s" % (os.path.getsize(recording), int(os.path.getmtime(recording)), model)
    words = None
    if os.path.exists(cache):
        c = load_json(cache)
        if c.get("stamp") == stamp:
            words = c["words"]
            log("using cached transcript (%d words)" % len(words))
    if words is None:
        log("transcribing with Whisper %s (this takes ~1 min per 10 min of audio)..." % model)
        words = run_whisper(a16, model, log)
        save_json({"stamp": stamp, "words": words}, cache)
        log("transcript: %d words" % len(words))
    if not words:
        raise SystemExit("no speech detected in the recording")

    n_frames = int(len(a16) / (16000 * FR))
    keep = np.ones(n_frames, bool)
    report = {"retake_cuts": [], "unmatched_sentences": [], "silence_removed_s": 0.0}
    cut_ranges_all = []

    # ---- retakes
    if retakes and storyboard:
        sentences = []
        for sc in storyboard["scenes"]:
            sentences.extend(split_sentences(scene_text(sc)))
        T, tw = word_tokens(words)
        chosen, C, missing = choose_takes(sentences, T, log)
        for i in missing:
            report["unmatched_sentences"].append(sentences[i])
        sel = [(i, c) for i, c in enumerate(chosen) if c is not None]
        cut_ranges = []
        flat = [c for _, c in sel]
        bounds = [(-1, None)] + [(c["e"], c) for c in flat]
        # gaps between consecutive chosen windows (+ before first / after last)
        spans = []
        prev_end_tok = -1
        for (i, c) in sel:
            spans.append((prev_end_tok, c["s"], i))
            prev_end_tok = c["e"]
        spans.append((prev_end_tok, len(T), None))
        chosen_set = {(c["s"], c["e"]) for c in flat}
        for (a, b, i) in spans:
            if b - a <= 2:
                continue
            gap_tokens = range(a + 1, b)
            flagged = False
            for cl in C:
                for c in cl:
                    if (c["s"], c["e"]) in chosen_set:
                        continue
                    if c["s"] > a and c["e"] < b:
                        flagged = True
            if not flagged and i is not None and a >= 0:
                nxt = tokens(sentences[i])[:2]
                for p in range(a + 1, b - 1):
                    if T[p:p + 2] == nxt and p + 2 < b:
                        flagged = True
                        break
            if flagged:
                ta = words[tw[a]]["end"] if a >= 0 else 0.0
                tb = words[tw[b]]["start"] if b < len(T) else raw_dur
                cut_ranges.append((ta + (0.12 if a >= 0 else 0.0), tb - 0.05))
                snippet = " ".join(words[tw[k]]["w"] for k in range(a + 1, min(b, a + 14)))
                report["retake_cuts"].append({"from": round(ta, 2), "to": round(tb, 2), "text": snippet})
        for (ta, tb) in cut_ranges:
            if tb > ta:
                keep[int(ta / FR):int(tb / FR)] = False
                cut_ranges_all.append((ta, tb))
    # ---- leading / trailing
    kept_words = [w for w in words if keep[min(int(w["start"] / FR), n_frames - 1)]]
    if not kept_words:
        raise SystemExit("all audio was cut as retakes - check the script vs recording")
    keep[:max(0, int((kept_words[0]["start"] - 0.05) / FR))] = False
    keep[int((kept_words[-1]["end"] + 0.15) / FR):] = False

    # ---- silence compression
    rms = np.sqrt(np.convolve(a16.astype(np.float64) ** 2, np.ones(160) / 160, mode="same")[::160][:n_frames] + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    floor = float(np.percentile(db[keep], 10)) if keep.any() else -80
    thr = min(max(floor + 9, -55.0), -32.0)
    sil = db < thr
    sentence_ends = [w["end"] for w in words if re.search(r"[.?!][\"')\]]*$", w["w"])]
    i = 0
    min_fr = int(min_silence / FR)
    removed = 0
    while i < n_frames:
        if keep[i] and sil[i]:
            j = i
            while j < n_frames and keep[j] and sil[j]:
                j += 1
            if j - i >= min_fr:
                t_start = i * FR
                near_end = any(-0.2 <= t_start - se <= 0.4 for se in sentence_ends)
                g = int(round((gap_sentence if near_end else gap_inner) / FR))
                if j - i > g:
                    head = g // 2
                    keep[i + head:j - (g - head)] = False
                    removed += (j - i) - g
            i = j
        else:
            i += 1
    report["silence_removed_s"] = round(removed * FR, 1)

    # ---- assemble
    seg_raw, seg_new = [], []
    pieces = []
    f = 0
    pos = 0.0
    while f < n_frames:
        if keep[f]:
            g = f
            while g < n_frames and keep[g]:
                g += 1
            s0, s1 = int(f * FR * SR), min(int(g * FR * SR), len(a48))
            chunk = a48[s0:s1].copy()
            fade = min(96, len(chunk) // 2)
            if fade:
                chunk[:fade] *= np.linspace(0, 1, fade)
                chunk[-fade:] *= np.linspace(1, 0, fade)
            pieces.append(chunk)
            seg_raw.append((f * FR, g * FR))
            seg_new.append(pos)
            pos += len(chunk) / SR
            f = g
        else:
            f += 1
    tight = np.concatenate(pieces)
    tight_path = os.path.join(outdir, "voice_tight.wav")
    write_wav(tight_path, tight)

    starts = [s[0] for s in seg_raw]

    def remap(t, end=False):
        """raw time -> tight time. Times inside a trimmed silence snap to the nearest kept speech."""
        k = bisect.bisect_right(starts, t) - 1
        if k < 0:
            return seg_new[0]
        a, b = seg_raw[k]
        if t <= b:
            return seg_new[k] + t - a
        if end or k + 1 >= len(seg_new):
            return seg_new[k] + (b - a)
        return seg_new[k + 1]

    out_words = []
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        if any(ta <= mid <= tb for ta, tb in cut_ranges_all):
            continue  # inside a removed retake / false start
        ns = remap(w["start"])
        ne = remap(w["end"], True)
        out_words.append({"w": w["w"], "start": round(ns, 3), "end": round(max(ne, ns + 0.02), 3)})
    save_json({"duration": pos, "words": out_words}, os.path.join(outdir, "words_tight.json"))

    # ---- polish: EQ, compression, loudness
    final = os.path.join(outdir, "voice_final.wav")
    ff = find_ffmpeg()
    flt = ("highpass=f=70,acompressor=threshold=-24dB:ratio=3:attack=5:release=80:makeup=2,"
           "loudnorm=I=-19:LRA=5:TP=-1.0")
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", tight_path, "-af", flt, "-ar", str(SR), "-ac", "1", final],
                   check=True)
    wpm = len(out_words) / (pos / 60.0) if pos else 0
    report.update({"raw_s": round(raw_dur, 1), "final_s": round(pos, 1), "words": len(out_words), "wpm": round(wpm)})
    write_report(os.path.join(outdir, "edit_report.md"), report)
    log("raw %.1fs -> final %.1fs | %d words | %d wpm | silence removed %.1fs | retake cuts: %d | unmatched sentences: %d" % (
        raw_dur, pos, len(out_words), wpm, report["silence_removed_s"], len(report["retake_cuts"]),
        len(report["unmatched_sentences"])))
    return final, os.path.join(outdir, "words_tight.json"), report


def write_wav(path, x):
    x = np.clip(x, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype("<i2").tobytes())


def write_report(path, r):
    L = ["# Edit report", "",
         "- raw length: %.1fs  ->  final length: %.1fs" % (r["raw_s"], r["final_s"]),
         "- words: %d  ·  pace after edit: %d wpm (reference channel: 187 wpm)" % (r["words"], r["wpm"]),
         "- silence removed: %.1fs" % r["silence_removed_s"], ""]
    L.append("## Retakes / false starts removed (%d)" % len(r["retake_cuts"]))
    for c in r["retake_cuts"]:
        L.append("- %.1fs-%.1fs: \"%s...\"" % (c["from"], c["to"], c["text"]))
    L.append("")
    L.append("## Script sentences not found in the recording (%d)" % len(r["unmatched_sentences"]))
    for s in r["unmatched_sentences"]:
        L.append("- " + s)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
