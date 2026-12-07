"""Style-fidelity audit: compares a storyboard (or a finished, timed project) against the numbers measured on the
10 reference 'Caleb Writes Code' videos.  FAIL = breaks the style; WARN = drifting; PASS = inside the reference range.
"""
import math, os, re, subprocess

from cm_common import tokens, scene_text, split_sentences, find_ffmpeg, load_json

WPM = 185.0
INK_OK = {"white", "yellow", "green", "magenta", "blue", "sky", "coral", "orange", "gray", "cyan"}
PALETTE_HEX = {"#ffffff": "white", "#ecf56e": "yellow", "#6efb7b": "green", "#f36dea": "magenta", "#6d78ec": "blue",
               "#6091dc": "sky", "#f16c6e": "coral", "#ffad2a": "orange", "#969696": "gray"}
GREETING = re.compile(r"^\s*(hey|hi|hello|welcome|what'?s up|good (morning|evening)|so today|in this video|guys)\b", re.I)
CTA = re.compile(r"(like and subscribe|subscribe|hit the bell|thanks for watching|see you (in|next)|smash)", re.I)


def _hex_dist(a, b):
    return math.sqrt(sum((int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) ** 2 for i in (1, 3, 5)))


def loudness(path):
    r = subprocess.run([find_ffmpeg(), "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"],
                       capture_output=True, text=True)
    i = re.findall(r"\bI:\s+(-?[\d.]+) LUFS", r.stderr)
    lra = re.findall(r"LRA:\s+([\d.]+) LU", r.stderr)
    return (float(i[-1]) if i else None, float(lra[-1]) if lra else None)


class Report:
    def __init__(self):
        self.rows = []

    def add(self, level, name, value, ref, note=""):
        self.rows.append((level, name, value, ref, note))

    def check_range(self, name, v, lo, hi, ref, warn_lo=None, warn_hi=None, note=""):
        if v is None:
            return
        wlo = lo if warn_lo is None else warn_lo
        whi = hi if warn_hi is None else warn_hi
        lvl = "PASS" if lo <= v <= hi else ("WARN" if wlo <= v <= whi else "FAIL")
        self.add(lvl, name, "%.1f" % v, ref, note)

    def text(self):
        w = max(len(r[1]) for r in self.rows) if self.rows else 10
        out = ["%-4s  %-*s  %-12s  %s" % (r[0], w, r[1], r[2], ("ref " + r[3] + ("  - " + r[4] if r[4] else ""))) for r in self.rows]
        fails = sum(r[0] == "FAIL" for r in self.rows)
        warns = sum(r[0] == "WARN" for r in self.rows)
        out.append("")
        out.append("style audit: %d FAIL, %d WARN, %d PASS" % (fails, warns, len(self.rows) - fails - warns))
        return "\n".join(out), fails


def audit(sb, audio=None, words_json=None, base_dir="."):
    R = Report()
    scenes = sb["scenes"]
    timed = all("t0" in s for s in scenes) and sb.get("meta", {}).get("duration")
    n_words = [len(scene_text(s).split()) for s in scenes]
    total_words = sum(n_words)
    dur = float(sb["meta"]["duration"]) if timed else total_words / WPM * 60
    mins = dur / 60.0
    R.add("INFO", "length", "%d:%02d" % (dur // 60, dur % 60), "5:00-14:00 (median ~10:00)", "%d words" % total_words)
    if timed:
        R.check_range("speaking pace (wpm)", total_words / mins, 175, 200, "180-193 on all 10", 168, 208)

    # ---- time of each scene and element
    starts, t = [], 0.0
    for i, s in enumerate(scenes):
        starts.append(s["t0"] if timed else t)
        t += n_words[i] / WPM * 60
    events, pointers, cutaways = [], [], []
    for i, s in enumerate(scenes):
        sd = (scenes[i + 1]["t0"] if (timed and i + 1 < len(scenes)) else (dur if timed else starts[i] + n_words[i] / WPM * 60)) - starts[i]
        tk = tokens(scene_text(s))
        for el in s.get("elements", []):
            et = el.get("t") if timed else None
            if et is None and el.get("cue"):
                ct = tokens(el["cue"])
                pos = next((p for p in range(len(tk)) if tk[p:p + len(ct)] == ct), 0) if ct else 0
                et = starts[i] + pos / max(len(tk), 1) * sd
            if et is None:
                continue
            typ = el.get("type", "text")
            events.append(et)
            if typ == "pointer":
                pointers.append(et)
            if typ == "cutaway":
                cutaways.append((et, float(el.get("t_end", et + float(el.get("dur", 6))) - et if timed else el.get("dur", 6))))
                for m in el.get("marks", []):
                    mt = m.get("t") if timed else et + 1
                    if mt is not None:
                        events.append(mt)
                        pointers.append(mt)
    events.sort()
    # cluster into "beats" exactly like the reference measurement: a new beat starts after a >1.2 s quiet gap
    beats, lastt = [], -99.0
    for e_ in events:
        if e_ - lastt > 1.2:
            beats.append(e_)
        lastt = e_
    R.check_range("visual beats / min", len(beats) / mins, 6.5, 14, "8-12 (median gap 3.5-5 s)", 5, 18)
    events = beats
    gaps = [b - a for a, b in zip([0.0] + events, events + [dur])]
    if gaps:
        mg = max(gaps)
        R.check_range("longest stretch with no visual change (s)", mg, 0, 9.5, "keep < ~9 s", 0, 14)
    R.check_range("red pointer arrows / min", len(pointers) / mins, 2.5, 8, "3-7 per min", 1.5, 11)
    if dur > 100:
        R.check_range("evidence cutaways / min", len(cutaways) / mins, 0.8, 3.2, "one every 20-60 s", 0.5, 4.5)
    for (ct, cd) in cutaways:
        if not (2.5 <= cd <= 16):
            R.add("WARN", "cutaway length", "%.1fs" % cd, "3-15 s", "at %.0f s" % ct)

    # ---- camera: the default view of each canvas must show it at a readable size; canvases with camera moves may reveal parts of a larger composition.
    try:
        from cm_render import Timeline
        tl = Timeline(sb, base_dir, timed=False, warn=lambda m: None)
        fixed = [z for ep, z in tl.zoom.items() if ep not in tl.moves_epochs]
        n_moves = sum(len(v) for v in tl.moves.values())
        R.add("PASS", "camera","%d camera move(s)" % n_moves,
              "moving camera allowed; default view of each canvas must fit")
        if fixed:
            zmin = min(fixed) * 100
            R.check_range("smallest default canvas scale (%)", zmin, 80, 100, ">= 80% so text keeps the reference size", 62, 100,
                          note="below 80%: the composition is too big for the frame - add camera moves to reveal it, or re-layout / split the canvas")
    except Exception as ex:  # audit must never crash a delivery
        R.add("WARN", "camera check", "skipped", str(ex)[:60])

    # ---- palette / ink
    for i, s in enumerate(scenes):
        ink = set()
        for el in s.get("elements", []):
            c = el.get("color")
            for key in ("color", "label_color"):
                c = el.get(key)
                if not c or el.get("type") in ("pointer", "cutaway"):
                    continue
                cl = str(c).lower()
                if cl == "red":
                    R.add("FAIL", "red used as ink", cl, "red is reserved for the pointer arrow", "scene %s" % s.get("id"))
                elif cl.startswith("#"):
                    near = min(_hex_dist(cl, h) for h in PALETTE_HEX)
                    if near > 70:
                        R.add("WARN", "off-palette color", cl, "use the sampled palette", "scene %s" % s.get("id"))
                    else:
                        ink.add(PALETTE_HEX[min(PALETTE_HEX, key=lambda h: _hex_dist(cl, h))])
                elif cl not in INK_OK:
                    R.add("WARN", "unknown color name", cl, "see visual-language.md", "scene %s" % s.get("id"))
                else:
                    ink.add(cl)
        if len(ink - {"white", "gray"}) > 4:
            R.add("WARN", "ink colors in one scene", str(len(ink)), "<= 4 besides white", "scene %s" % s.get("id"))

    # ---- hook / ending / voice
    first = split_sentences(scene_text(scenes[0]))
    last = split_sentences(scene_text(scenes[-1]))
    if first and GREETING.search(first[0]):
        R.add("FAIL", "cold open", first[0][:40], "no greeting / channel intro / 'in this video'")
    else:
        R.add("PASS", "cold open", "no greeting", "first sentence is already the topic")
    if last and CTA.search(" ".join(last[-2:])):
        R.add("FAIL", "ending", last[-1][:40], "no CTA / outro")
    else:
        R.add("PASS", "ending", "no CTA/outro", "ends on an idea or open question")
    allsent = [s for sc in scenes for s in split_sentences(scene_text(sc))]
    if allsent:
        lens = [len(x.split()) for x in allsent]
        R.check_range("mean sentence length (words)", sum(lens) / len(lens), 20, 32, "mean 27 / median 24", 16, 38)
        txt = " ".join(allsent).lower()
        nw = max(len(txt.split()), 1)
        we, you, i_ = (len(re.findall(r"\b%s\b" % p, txt)) * 1000 / nw for p in ("we", "you", "i"))
        R.add("INFO", "pronouns /1000w (we, you, I)", "%.0f, %.0f, %.0f" % (we, you, i_), "11, 9, 5")
        soft = len(re.findall(r"\b(actually|really|just|pretty|essentially|basically|arguably)\b", txt)) * 1000 / nw
        R.check_range("softeners /1000 words", soft, 8, 30, "actually/just/really ≈ 17", 4, 45)
        starts_and = sum(1 for x in allsent if re.match(r"(and|so|but|now,?)\b", x.lower())) / len(allsent)
        R.check_range("share of sentences opening And/So/But/Now (%)", starts_and * 100, 22, 60, "≈ 45%", 12, 75)

    # ---- structure
    chap = []
    for i, s in enumerate(scenes):
        name = s.get("chapter") or s.get("id")
        if chap and chap[-1][0] == name:
            chap[-1][1] += n_words[i]
        else:
            chap.append([name, n_words[i], i])
    for k, (name, w, i0) in enumerate(chap):
        secs = w / WPM * 60
        if k == 0 and secs > 60:
            R.add("WARN", "opening chapter", "%.0fs" % secs, "cold open + thesis within ~15-45 s of the first chapter")
        elif 0 < k < len(chap) - 1 and not (20 <= secs <= 150):
            R.add("WARN", "chapter length '%s'" % name, "%.0fs" % secs, "30-130 s")
    sp = [i for i, s in enumerate(scenes) if s.get("sponsor") or str(s.get("chapter", "")).lower().startswith("sponsor")]
    if sp:
        frac = sum(n_words[:sp[0]]) / max(total_words, 1)
        R.check_range("sponsor position (% of runtime)", frac * 100, 40, 57, "43-56% (median 45%)", 33, 62)
        sw = sum(n_words[i] for i in sp) / WPM * 60
        R.check_range("sponsor length (s)", sw, 55, 135, "58-132 s", 40, 160)
    else:
        R.add("INFO", "sponsor", "none", "9 of 10 reference videos had one at ~45%")
    title = sb.get("meta", {}).get("title", "")
    if title:
        ok = title.rstrip().endswith(("..", "..?"))
        R.add("PASS" if ok else "WARN", "title grammar", title[:34], "lowercase-leaning, trailing '..' or '..?' (acronyms stay caps)")

    # ---- audio (finished project)
    if audio and os.path.exists(audio):
        lufs, lra = loudness(audio)
        R.check_range("integrated loudness (LUFS)", lufs, -21.0, -17.0, "-16.7..-20.9 (mean -19.0)", -22.5, -15.5)
        if lra is not None:
            R.add("INFO", "loudness range (LU)", "%.1f" % lra, "4.0-6.4 (a flat/TTS voice reads lower)")
    if words_json and os.path.exists(words_json):
        w = load_json(words_json)["words"]
        gp = sorted(b["start"] - a["end"] for a, b in zip(w, w[1:]))
        if gp:
            med = gp[len(gp) // 2]
            share = sum(g > 0.5 for g in gp) / len(gp) * 100
            R.check_range("inter-word gap median (s)", med, 0, 0.06, "0.00 in the reference", 0, 0.12)
            R.check_range("gaps > 0.5 s (%)", share, 0, 1.0, "0.1% in the reference", 0, 3)
    return R
