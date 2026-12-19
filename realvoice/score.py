#!/usr/bin/env python3
"""
Score speech-to-text output against the Real-Voice reference transcripts.

    python -m realvoice.score --hyp my_outputs/ --out my_scores.csv

The benchmark unit is a 15-minute session: each call is cut into 900-second windows (data/public/sessions.csv) and every
session is sent to a system as its own recording. scripts/download_audio.sh downloads the session audio. One JSON file per session in --hyp, named <session>.json:

    {"segments": [{"start": 12.31, "end": 14.02, "speaker": "A", "text": "so yeah I have been"}, ...]}

  * start / end   seconds from the start of the session. Words or longer segments both work.
  * speaker       any label; it only has to mean the same person for the whole session.
  * text          what was said. Leave it empty ("") if your system only labels speakers; you then get DER and speaker count.
  * If your system gives no timestamps, set start and end to null: you get WER and CER only.
  * "subword_tokens": true at the top level means each segment is a sub-word token and a leading space starts a new word.

What is reported, per session and pooled per language (pooled = total errors / total reference words):

  cpWER   concatenated minimum-permutation WER, the ranking metric. Each speaker's words are joined, the system's speakers are
          paired with the reference speakers in the way that gives the fewest errors, and the errors are divided by the
          reference word count. Computed with MeetEval; above 20 speaker labels the same calculation is done here.
  WER     word error rate on all words in time order, speakers ignored.
  CER     the same on characters.
  speaker count error   |speakers found - speakers in the reference|, averaged over sessions.
  DER     diarization error rate, +/-250 ms collar, overlapped speech skipped, scored over the session minus the spans left out.

Every session in data/public/sessions.csv is scored: each has three or more people speaking.
Hindi and Bengali are scored script-blind (realvoice/scriptblind.py); --strict turns that off.
Spans the reviewers could not transcribe (<session>.unscored.json) are left out for everyone.
"""
import argparse, collections, csv, glob, json, os, re, sys

import numpy as np
from rapidfuzz.distance import Levenshtein
from scipy.optimize import linear_sum_assignment

from .prep import normalize_for_scoring, _english_normalizer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILL = re.compile(r"^(u+h+|u+m+|u+h+m+|h+m+|m+h+m+|m{2,}|e+r+m+|a+h+m+)$")
HI_FILL = {"अं", "उम", "उम्म", "हम्म", "ह्म्म", "उह", "अह", "हम्"}
MAP = {"ok": "okay", "etcetera": "etc", "cetera": "etc", "alright": "all right", "gonna": "going to", "wanna": "want to", "gotta": "got to", "yea": "yeah"}
DEV = str.maketrans("०१२३४५६७८९", "0123456789")
JOIN_WORDS, JOIN_DER = 1.2, 0.25          # seconds: a speaker's words this close form one segment; DER spans this close are joined


def equivalents(words, language):
    """Forms that count as the same word: 11/eleven, etc./et cetera, uh/uhh, ok/okay; Hindi nukta and chandrabindu variants."""
    en = _english_normalizer()
    s = re.sub(r"\bet cetera\b", "etc", " ".join(words))
    toks = s.split()
    if not language.startswith("English"):
        out, run = [], []

        def flush():
            if run:
                out.extend((en(" ".join(run)) if en else " ".join(run)).split())
                run.clear()

        for t in toks:
            t = t.translate(DEV).replace("\u093c", "").replace("\u0901", "\u0902")
            if re.fullmatch(r"[a-z0-9']+", t):
                run.append(t)
            else:
                flush()
                out.append(t)
        flush()
        toks = out
    res = []
    for t in toks:
        if FILL.match(t) or t in HI_FILL:
            continue
        res.extend(MAP.get(t, t).split())
    return res


def cp_errors_direct(ref, hyp):
    """cpWER errors by MeetEval's definition, without its 20-speaker limit."""
    def streams(L):
        d = collections.defaultdict(list)
        for x in sorted(L, key=lambda x: x["start_time"]):
            d[x["speaker"]].extend(x["words"].split())
        return list(d.values())

    R, H = streams(ref), streams(hyp)
    n = max(len(R), len(H))
    R += [[]] * (n - len(R))
    H += [[]] * (n - len(H))
    C = np.array([[Levenshtein.distance(r, h) for h in H] for r in R])
    i, j = linear_sum_assignment(C)
    return int(C[i, j].sum())


def cp_errors(ref, hyp, session):
    if max(len({x["speaker"] for x in ref}), len({x["speaker"] for x in hyp})) > 20:
        return cp_errors_direct(ref, hyp)
    from meeteval.io import SegLST
    from meeteval.wer import cpwer
    return cpwer(SegLST.new(ref), SegLST.new(hyp))[session].errors


def load_reference(refs, session, language):
    ref = json.load(open(os.path.join(refs, session + ".seglst.json"), encoding="utf-8"))
    uns_path = os.path.join(refs, session + ".unscored.json")
    uns = json.load(open(uns_path, encoding="utf-8")) if os.path.exists(uns_path) else []
    R = []
    for s in ref:
        w = equivalents(s["words"].split(), language)
        if w:
            R.append(dict(session_id=session, speaker=s["speaker"], start_time=s["start_time"], end_time=s["end_time"], words=" ".join(w)))
    return R, uns


def hyp_words(doc):
    """(start, end, speaker, word) for every word; a segment's time is spread evenly over its words."""
    S, W = doc["segments"], []
    if doc.get("subword_tokens"):
        cur = None
        for s in S:
            tx = s.get("text") or ""
            if not tx:
                continue
            if cur is None or tx[:1].isspace() or str(s.get("speaker")) != cur[2]:
                if cur and cur[3].strip():
                    W.append(tuple(cur))
                cur = [s["start"], s["end"], str(s.get("speaker")), tx.strip()]
            else:
                cur[1] = s["end"]
                cur[3] += tx
        if cur and cur[3].strip():
            W.append(tuple(cur))
    else:
        for s in S:
            ws = (s.get("text") or "").split()
            if not ws:
                continue
            d = (s["end"] - s["start"]) / len(ws)
            W += [(s["start"] + i * d, s["start"] + (i + 1) * d, str(s.get("speaker")), w) for i, w in enumerate(ws)]
    return [(st, max(en, st + 0.001), sp, w) for st, en, sp, w in W]      # a reversed or zero-length span stays in the text metrics


def der(R, S, uns, seconds):
    """DER over [0, seconds] minus the unscored spans. Same-speaker spans up to 0.25 s apart are joined; non-positive spans are ignored."""
    from pyannote.core import Annotation, Segment, Timeline
    from pyannote.metrics.diarization import DiarizationErrorRate
    ra, ha = Annotation(), Annotation()
    for s in R:
        ra[Segment(s["start_time"], max(s["end_time"], s["start_time"] + 0.01)), len(ra)] = s["speaker"]
    last, spans, hs = {}, [], set()
    for x in sorted((x for x in S if x.get("start") is not None and x.get("end") is not None and x["end"] > x["start"]), key=lambda x: x["start"]):
        sp = str(x.get("speaker"))
        hs.add(sp)
        if sp in last and x["start"] - last[sp][1] <= JOIN_DER:
            last[sp][1] = max(last[sp][1], x["end"])
        else:
            last[sp] = [x["start"], x["end"]]
            spans.append((sp, last[sp]))
    for sp, (a, b) in spans:
        ha[Segment(a, b), len(ha)] = sp
    uem = Timeline([Segment(0, seconds)])
    holes = [Segment(u["start_time"], u["end_time"]) for u in uns if u["end_time"] > u["start_time"]]
    if holes:
        uem = uem.extrude(Timeline(holes).support())
    d = DiarizationErrorRate(collar=0.5, skip_overlap=True)(ra, ha, uem=uem, detailed=True)
    return dict(der_total=d["total"], der_missed=d["missed detection"], der_false_alarm=d["false alarm"], der_confusion=d["confusion"]), len(hs)


def score_session(hyp_path, refs, session, language, seconds, blind=None):
    """Counts and rates for one session. `blind` is a scriptblind.Remapper for Hindi and Bengali, or None for strict scoring."""
    R, uns = load_reference(refs, session, language)
    doc = json.load(open(hyp_path, encoding="utf-8"))
    S = doc["segments"]
    has_text = any((s.get("text") or "").strip() for s in S)
    timed = all(s.get("start") is not None and s.get("end") is not None for s in S if (s.get("text") or "").strip())
    labelled = any(s.get("speaker") is not None for s in S)
    rw = [x for s in sorted(R, key=lambda s: s["start_time"]) for x in s["words"].split()]
    row = dict(session=session, language=language, ref_words=len(rw), ref_chars=len("".join(rw)), ref_speakers=len({s["speaker"] for s in R}))
    remap = (lambda ws: blind.remap(ws, session)) if blind else (lambda ws: ws)

    if not S:                                        # an empty output: every reference word is missed
        d, _ = der(R, [], uns, seconds)
        row.update(d, cp_errors=len(rw), wer_errors=len(rw), cer_errors=row["ref_chars"], hyp_speakers=0, speaker_count_error=row["ref_speakers"])
        return row

    if not has_text:                                 # speaker turns only: DER and speaker count
        d, hs = der(R, S, uns, seconds)
        row.update(d, hyp_speakers=hs, speaker_count_error=abs(hs - row["ref_speakers"]))
        return row

    if not timed:                                    # no timestamps: WER and CER only
        rt = [(s["start_time"], s["end_time"]) for s in sorted(R, key=lambda s: s["start_time"]) for _ in s["words"].split()]
        hw = [w for s in S for w in remap(equivalents(normalize_for_scoring(s.get("text") or "", language), language))]
        drop = set()
        if uns:                                      # words the alignment places inside an unscored span are not charged
            for tag, i1, i2, j1, j2 in Levenshtein.opcodes(rw, hw):
                if tag != "insert":
                    continue
                a = rt[i1 - 1] if i1 > 0 else (0.0, 0.0)
                b = rt[i1] if i1 < len(rt) else (1e9, 1e9)
                lo, hi = (a[0], a[1]) if a == b else (min(a[1], b[0]) - 1.0, max(a[1], b[0]) + 1.0)
                if any(u["start_time"] <= hi and u["end_time"] >= lo for u in uns):
                    drop.update(range(j1, j2))
        hw = [w for j, w in enumerate(hw) if j not in drop]
        row.update(wer_errors=Levenshtein.distance(rw, hw), cer_errors=Levenshtein.distance("".join(rw), "".join(hw)))
        return row

    keep = sorted((w for w in hyp_words(doc) if not any(u["start_time"] <= (w[0] + w[1]) / 2 <= u["end_time"] for u in uns)), key=lambda x: x[0])
    segs = []
    for st, en, spk, text in keep:                   # a speaker's words up to 1.2 s apart form a segment
        if segs and segs[-1]["speaker"] == spk and st - segs[-1]["end_time"] <= JOIN_WORDS:
            segs[-1]["end_time"] = en
            segs[-1]["raw"] += " " + text
        else:
            segs.append(dict(session_id=session, speaker=spk, start_time=st, end_time=en, raw=text))
    for g in segs:
        g["words"] = " ".join(remap(equivalents(normalize_for_scoring(g.pop("raw"), language), language)))
    segs = [g for g in segs if g["words"]]
    hw = [x for s in segs for x in s["words"].split()]
    row.update(wer_errors=Levenshtein.distance(rw, hw), cer_errors=Levenshtein.distance("".join(rw), "".join(hw)))
    if not labelled:                                 # words without speaker labels: cpWER and DER are not defined
        return row
    cp = cp_errors(R, segs or [dict(session_id=session, speaker="x", start_time=0.0, end_time=0.1, words="")], session)
    hs = len({x["speaker"] for x in segs})
    d, _ = der(R, [s for s in S if (s.get("text") or "").strip()], uns, seconds)
    row.update(d, cp_errors=cp, hyp_speakers=hs, speaker_count_error=abs(hs - row["ref_speakers"]))
    return row


RATES = [("cpwer", "cp_errors", "ref_words"), ("wer", "wer_errors", "ref_words"), ("cer", "cer_errors", "ref_chars")]


def with_rates(row):
    for name, num, den in RATES:
        if num in row and row[den]:
            row[name] = round(100 * row[num] / row[den], 2)
    if row.get("der_total"):
        row["der"] = round(100 * (row["der_missed"] + row["der_false_alarm"] + row["der_confusion"]) / row["der_total"], 2)
    return row


def pooled(rows):
    out = {}
    for name, num, den in RATES:
        rs = [r for r in rows if num in r]
        if rs and sum(r[den] for r in rs):
            out[name] = 100 * sum(r[num] for r in rs) / sum(r[den] for r in rs)
    rs = [r for r in rows if r.get("der_total")]
    if rs:
        out["der"] = 100 * sum(r["der_missed"] + r["der_false_alarm"] + r["der_confusion"] for r in rs) / sum(r["der_total"] for r in rs)
    rs = [r for r in rows if "speaker_count_error" in r]
    if rs:
        out["speaker_count_error"] = sum(r["speaker_count_error"] for r in rs) / len(rs)
    return out


COLS = ["session", "language", "scoring", "ref_words", "ref_chars", "ref_speakers", "hyp_speakers", "speaker_count_error", "cp_errors", "cpwer",
        "wer_errors", "wer", "cer_errors", "cer", "der", "der_total", "der_missed", "der_false_alarm", "der_confusion"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score system output against the Real-Voice references.")
    ap.add_argument("--hyp", required=True, help="folder with one <session>.json per 15-minute session")
    ap.add_argument("--refs", default=os.path.join(HERE, "data", "public", "references"))
    ap.add_argument("--sessions", default=os.path.join(HERE, "data", "public", "sessions.csv"))
    ap.add_argument("--strict", action="store_true", help="no script-blind matching for Hindi and Bengali")
    ap.add_argument("--out", help="write per-session results to this CSV")
    a = ap.parse_args(argv)
    sessions = {r["session"]: r for r in csv.DictReader(open(a.sessions, encoding="utf-8"))}
    blind = None
    if not a.strict:
        from .scriptblind import Remapper
        blind = Remapper(a.refs, sessions)
    rows = []
    for p in sorted(glob.glob(os.path.join(a.hyp, "*.json"))):
        s = os.path.basename(p)[:-5]
        if s not in sessions or sessions[s].get("scored", "yes") != "yes" or int(sessions[s]["reference_words"]) == 0:
            continue
        lang = sessions[s]["language"]
        sb = blind if blind and blind.applies(lang) else None
        r = with_rates(score_session(p, a.refs, s, lang, float(sessions[s]["seconds"]), sb))
        r["scoring"] = "script-blind" if sb else "strict"
        rows.append(r)
        print(f"{s:18s} {lang:22s} " + "  ".join(f"{k} {r[k]:6.2f}" for k in ("cpwer", "wer", "cer", "der") if k in r), flush=True)
    if not rows:
        sys.exit("no <session>.json files in --hyp match a session in data/public/sessions.csv")
    print()
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r["language"]].append(r)
        if r["language"].startswith("English"):
            groups["English, all"].append(r)
    for g in sorted(groups):
        t = pooled(groups[g])
        print(f"{g:22s} {len(groups[g]):3d} sessions  " + "  ".join(f"{k} {v:6.2f}" for k, v in t.items()))
    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        print("\nwrote", a.out)


if __name__ == "__main__":
    main()
