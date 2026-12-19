#!/usr/bin/env python3
"""
realvoice_prep.py - clean RealVoice reference transcripts and build scoring copies.

For every transcript it writes, without touching the original:
  <name> - cleaned.txt     verbatim transcript with deterministic clean-up only
  <name>.seglst.json       scoring reference (SegLST: session_id, speaker, start_time, end_time, words)
  <name>.unscored.json     time ranges to leave out of scoring (foreign-language / inaudible segments)
and for the whole run:
  change_log.csv           one row per edit made in a cleaned copy
  flagged.csv              things a human should look at (nothing is changed for these)
  summary.csv              per-file counts

Model output must go through the SAME normalizer before scoring:
  from realvoice_prep import normalize_for_scoring
  words = normalize_for_scoring(text, lang)

Usage:
  python3 realvoice_prep.py --in <folder of transcripts> --out <output folder> [--dry-run]
Language is read from the file path (a folder or file name containing e.g. "Bengali", "English (India)").
"""
import argparse, csv, json, os, re, sys, unicodedata as U

# ---------------------------------------------------------------- languages
TRACKS = ["English (India)", "English (Philippines)", "English (United States)", "Hindi", "Bengali",
          "Tamil", "Tagalog", "Korean", "Spanish", "Arabic"]
EXPECTED_SCRIPTS = {  # scripts allowed in a track besides Latin
    "Hindi": {"DEVANAGARI"}, "Bengali": {"BENGALI"}, "Tamil": {"TAMIL"}, "Korean": {"HANGUL"},
    "Arabic": {"ARABIC"}, "English (India)": {"DEVANAGARI"},
}

def track_from_path(path):
    for t in sorted(TRACKS, key=len, reverse=True):
        if t.lower() in path.lower():
            return t
    return None

# ---------------------------------------------------------------- characters
INDIC = "\u0900-\u0963\u0966-\u097F\u0980-\u09FF\u0B80-\u0BFF"      # Devanagari (no danda), Bengali, Tamil
LATIN = "A-Za-z0-9\u00C0-\u024F"
VOWEL = {  # dependent vowel sign -> independent vowel letter
    "া": "আ", "ি": "ই", "ী": "ঈ", "ু": "উ", "ূ": "ঊ", "ৃ": "ঋ", "ে": "এ", "ৈ": "ঐ", "ো": "ও", "ৌ": "ঔ",
    "ா": "ஆ", "ி": "இ", "ீ": "ஈ", "ு": "உ", "ூ": "ஊ", "ெ": "எ", "ே": "ஏ", "ை": "ஐ", "ொ": "ஒ", "ோ": "ஓ", "ௌ": "ஔ",
    "ा": "आ", "ि": "इ", "ी": "ई", "ु": "उ", "ू": "ऊ", "े": "ए", "ै": "ऐ", "ो": "ओ", "ौ": "औ",
}
INVISIBLE = {"\u200b": "ZWSP", "\ufeff": "BOM", "\u25cc": "dotted circle", "\u00ad": "soft hyphen"}

def script_of(ch):
    if ch in "\u0964\u0965":                    # danda: shared punctuation, used in Bengali too
        return None
    if ch.isascii():
        return "LATIN" if ch.isalpha() else None
    try:
        name = U.name(ch)
    except ValueError:
        return None
    for s in ("DEVANAGARI", "BENGALI", "TAMIL", "HANGUL", "CJK", "HIRAGANA", "KATAKANA", "GREEK", "CYRILLIC",
              "ARABIC", "GUJARATI", "GURMUKHI", "TELUGU", "KANNADA", "MALAYALAM", "THAI", "HEBREW"):
        if s in name:
            return s
    return "LATIN" if "LATIN" in name else None

# ---------------------------------------------------------------- tags
TAG_MAP = [  # (pattern, replacement) applied to the cleaned verbatim copy
    (r"\((?:laughing|laughs|laughter|chuckles|chuckling)\)", "[laughs]"),
    (r"\((?:coughing|coughs|cough)\)", "[cough]"),
    (r"\[(?:chuckles|laughing|laughter)\]", "[laughs]"),
    (r"\[(?:हँसते हुए|हँसने की आवाज़|हँसी)\]", "[laughs]"),
    (r"\[अस्पष्ट[^\]]*\]", "[inaudible]"),
    (r"\[(?:background noise|BG SPEECH|bg noise)\]", "[BG NOISE]"),
]
FOREIGN_TAG = re.compile(r"\[foreign language[^\]]*\]", re.I)
INAUDIBLE_TAG = re.compile(r"\[(?:inaudible|अस्पष्ट)[^\]]*\]", re.I)
ANY_TAG = re.compile(r"\[[^\]]{0,80}\]|\((?:[a-z]+ing|laughs|coughs|cough|laughter|chuckles)\)")

# ---------------------------------------------------------------- parsing
SEG_HMS = re.compile(r"^(\s*\[(\d+):(\d+):(\d+(?:\.\d+)?)\s*-\s*(\d+):(\d+):(\d+(?:\.\d+)?)\]\s*(Speaker\s*\d+)\s*:\s?)(.*)$")
SEG_SEC = re.compile(r"^(\s*\[(\d+(?:\.\d+)?)\s*[–-]\s*(\d+(?:\.\d+)?)\]\s*(Speaker\s*\d+)\s*:\s?)(.*)$")

def parse_line(line):
    m = SEG_HMS.match(line)
    if m:
        g = m.groups()
        st = int(g[1]) * 3600 + int(g[2]) * 60 + float(g[3])
        en = int(g[4]) * 3600 + int(g[5]) * 60 + float(g[6])
        return g[0], st, en, re.sub(r"\s+", " ", g[7]), g[8]
    m = SEG_SEC.match(line)
    if m:
        g = m.groups()
        return g[0], float(g[1]), float(g[2]), re.sub(r"\s+", " ", g[3]), g[4]
    return None

# ---------------------------------------------------------------- 1. clean the verbatim copy
def clean_text(text, track, log, flag):
    """Deterministic clean-up of one transcript line. Returns the new text."""
    out = U.normalize("NFC", text)
    if out != text:
        log("nfc", text, out)
    for ch, name in INVISIBLE.items():
        if ch in out:
            new = out.replace(ch, "")
            log("remove " + name, out, new)
            out = new

    # tag styles -> one style
    for pat, rep in TAG_MAP:
        new = re.sub(pat, rep, out)
        if new != out:
            log("tag style", out, new)
            out = new

    # stray characters from a script that does not belong in this track
    allowed = {"LATIN"} | EXPECTED_SCRIPTS.get(track, set())
    for w in out.split():
        if ANY_TAG.fullmatch(w):
            continue
        bad = {script_of(c) for c in w} - allowed - {None}
        if bad & {"CJK", "HIRAGANA", "KATAKANA", "GREEK", "CYRILLIC", "THAI", "HEBREW"}:
            new_w = "".join(c for c in w if script_of(c) not in bad)
            new = out.replace(w, new_w, 1)
            log("remove stray " + "/".join(sorted(bad)), w, new_w)
            flag("stray script removed, check the word against audio", w)
            out = new
        elif bad:
            flag("unexpected script " + "/".join(sorted(bad)), w)

    # English word + native suffix written together -> hyphen (+ full vowel letter)
    def fix(m):
        ch = m.group(2)
        if ch in VOWEL:
            return m.group(1) + "-" + VOWEL[ch]
        if U.category(ch) in ("Mn", "Mc"):       # virama, anusvara... not safe to auto-fix
            flag("combining mark after Latin letter", m.group(0))
            return m.group(0)
        return m.group(1) + "-" + ch
    new = re.sub(r"([A-Za-z\u00C0-\u024F])([%s])" % INDIC, fix, out)   # letters only: 12वीं, 1টা stay as written
    if new != out:
        for a, b in zip(out.split(), new.split()):
            if a != b:
                log("suffix hyphen", a, b)
        out = new

    # a dependent vowel sign with nothing in front of it
    for m in re.finditer(r"(?:^|\s)([%s])" % "".join(VOWEL), out):
        flag("vowel sign at start of word", out[m.start():m.start() + 12])
    return out

# ---------------------------------------------------------------- 2. scoring normalizer (reference AND model output)
PUNCT = re.compile(r"[\u0964\u0965\u2026.,?!;:\"'“”‘’`´()\[\]{}<>«»¿¡/\\|*_~^=+#@&%$₹€£¥]")
_whisper_en = None

def _english_normalizer():
    global _whisper_en
    if _whisper_en is None:
        try:
            from whisper_normalizer.english import EnglishTextNormalizer
            _whisper_en = EnglishTextNormalizer()
        except Exception:
            _whisper_en = False
    return _whisper_en

def normalize_for_scoring(text, track=None, is_reference=False):
    """Return the list of words to score. Use for the reference and for every model's output."""
    t = U.normalize("NFC", text)
    for ch in list(INVISIBLE) + ["\u200c", "\u200d"]:
        t = t.replace(ch, "")
    t = ANY_TAG.sub(" ", t)                                   # all non-speech tags, both bracket styles
    # cut-off fragments of 1-3 letters ("w-", "the--") are dropped on BOTH sides, so a system is
    # neither charged for writing one nor for leaving it out (is_reference is kept for compatibility)
    t = re.sub(r"(?<!\S)[^\W\d_]{1,3}(?:--+|[-–—])(?=\s|$|[.,?!…])", " ", t)
    t = re.sub(r"(?<=\d)[,](?=\d{3}\b)", "", t)                # 67,000 -> 67000
    en = _english_normalizer() if (track or "").startswith("English") else None
    if en and not re.search("[%s]" % INDIC, t):
        t = en(t)                                              # numbers, contractions, fillers, spelling
    t = re.sub(r"[-–—‐‑]", " ", t)
    t = PUNCT.sub(" ", t)
    # split where the script changes, and turn a leading vowel sign into the full vowel
    t = re.sub(r"([%s])([%s])" % (LATIN, INDIC), lambda m: m.group(1) + " " + VOWEL.get(m.group(2), m.group(2)), t)
    t = re.sub(r"([%s])([%s])" % (INDIC, LATIN), r"\1 \2", t)
    t = re.sub(r"(\d)([^\W\d_])", r"\1 \2", t)                  # 11시 -> 11 시, 1st -> 1 st
    t = re.sub(r"([^\W\d_])(\d)", r"\1 \2", t)
    t = t.lower()
    # strip accents on Latin letters only (Nestlé = Nestle); Indic marks are left alone
    t = "".join(c for c in U.normalize("NFD", t) if not (U.category(c) == "Mn" and ord(c) < 0x0370))
    t = U.normalize("NFC", t)
    return t.split()

# ---------------------------------------------------------------- driver
def process(path, rel, out_dir, dry, rows_log, rows_flag, max_mask=20.0):
    track = track_from_path(rel)
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().split("\n")
    segs, cleaned = [], []
    n_log0, n_flag0 = len(rows_log), len(rows_flag)
    for i, line in enumerate(lines, 1):
        p = parse_line(line.rstrip("\r"))
        if not p:
            cleaned.append(line)
            continue
        prefix, st, en, spk, text = p
        ts = "%02d:%02d:%06.3f" % (st // 3600, st % 3600 // 60, st % 60)
        log = lambda rule, a, b: rows_log.append([rel, i, ts, rule, a, b])
        flag = lambda why, what: rows_flag.append([rel, i, ts, what, why])
        new = clean_text(text, track, log, flag)
        cleaned.append(prefix + new)
        segs.append((st, en, spk, new))
    if len(segs) < 5:
        return None
    parent = os.path.basename(os.path.dirname(rel))
    session = parent if " - " in parent else os.path.splitext(os.path.basename(rel))[0]
    seglst, unscored, w_all, w_out, digits, n_foreign, n_inaud, n_inaud_kept = [], [], 0, 0, 0, 0, 0, 0
    for st, en, spk, text in segs:
        words = normalize_for_scoring(text, track, is_reference=True)
        w_all += len(words)
        digits += sum(1 for w in words if w.isdigit())
        fo, ina = FOREIGN_TAG.search(text), INAUDIBLE_TAG.search(text)
        n_foreign += len(FOREIGN_TAG.findall(text)); n_inaud += len(INAUDIBLE_TAG.findall(text))
        # leave the segment out of scoring: always for foreign-language speech, and for
        # inaudible speech when the segment is short enough that the range is tight
        if fo or (ina and en - st <= max_mask):
            unscored.append({"start_time": st, "end_time": en, "reason": (fo or ina).group(0)})
            w_out += len(words)
            continue
        if ina:
            n_inaud_kept += 1
        if words:
            seglst.append({"session_id": session, "speaker": spk, "start_time": st, "end_time": en, "words": " ".join(words)})
    stat = dict(file=rel, track=track or "?", segments=len(segs), edits=len(rows_log) - n_log0, flagged=len(rows_flag) - n_flag0,
                ref_words=w_all, words_in_unscored_segments=w_out, pct_unscored=round(100 * w_out / max(1, w_all), 1),
                unscored_segments=len(unscored), foreign_tags=n_foreign, inaudible_tags=n_inaud,
                inaudible_in_long_segments_kept=n_inaud_kept, number_words=digits,
                advice="DROP: a quarter or more of the call is not transcribed" if w_out >= 0.25 * max(1, w_all) else "")
    if not dry:
        base = os.path.join(out_dir, os.path.splitext(rel)[0])
        os.makedirs(os.path.dirname(base), exist_ok=True)
        with open(base + " - cleaned.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(cleaned))
        json.dump(seglst, open(base + ".seglst.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump(unscored, open(base + ".unscored.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    return stat

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip", default="removed,_old,DELETE,Archived", help="comma list; paths containing any are skipped")
    ap.add_argument("--max-mask-seconds", type=float, default=20.0,
                    help="an [inaudible] segment is left out of scoring only if it is at most this long")
    a = ap.parse_args()
    skip = [s for s in a.skip.split(",") if s]
    rows_log, rows_flag, stats = [], [], []
    for root, _, files in os.walk(a.src):
        for fn in sorted(files):
            if not fn.lower().endswith(".txt") or fn.endswith(" - cleaned.txt"):
                continue
            path = os.path.join(root, fn)
            rel = os.path.relpath(path, a.src)
            if any(s in rel for s in skip):
                continue
            st = process(path, rel, a.out, a.dry_run, rows_log, rows_flag, a.max_mask_seconds)
            if st:
                stats.append(st)
    os.makedirs(a.out, exist_ok=True)
    def dump(name, header, rows):
        with open(os.path.join(a.out, name), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(header); w.writerows(rows)
    dump("change_log.csv", ["file", "line", "timestamp", "rule", "before", "after"], rows_log)
    dump("flagged.csv", ["file", "line", "timestamp", "text", "reason"], rows_flag)
    if stats:
        dump("summary.csv", list(stats[0]), [list(s.values()) for s in stats])
    print("%d transcripts, %d edits, %d flagged%s" % (len(stats), len(rows_log), len(rows_flag), "  (dry run: nothing written but the CSVs)" if a.dry_run else ""))
    if not _english_normalizer():
        print("note: whisper_normalizer not installed; English number/contraction normalization skipped (pip install whisper-normalizer)")

if __name__ == "__main__":
    main()
