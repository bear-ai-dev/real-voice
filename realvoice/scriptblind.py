"""
Script-blind matching for Hindi and Bengali.

Hindi and Bengali speakers mix English words into the conversation, and the reference writes those words in Latin script
("different reports हैं sales report"). Some systems write the same words in Devanagari or Bengali script
("डिफरेंट रिपोर्ट्स हैं, सेल्स रिपोर्ट"), which a strict comparison counts as errors even when the word was heard correctly.

Here a word in Devanagari or Bengali script in the system's output is replaced by an English word from the same session's
reference when the two sound the same: the local word is romanized (ITRANS), and both are reduced to a consonant skeleton
(vowels, h and y dropped; aspirates and similar sounds merged; at least three consonants). Words that the reviewers themselves
write in local script in the public Hindi or Bengali references (native_words.txt) or in the session's own reference are never
replaced. The reference is never changed.

The match is approximate: it can miss a word (spelled-out letters, a word the reviewers joined) and can occasionally pair a
local word with an English one that shares its consonants.
"""
import collections, json, os, re

DEVA = re.compile(r"[\u0900-\u097F]")
BENG = re.compile(r"[\u0980-\u09FF]")
LANGS = ("Hindi", "Bengali")


def _skeleton(r):
    for a, b in (("kh", "k"), ("gh", "g"), ("chh", "c"), ("ch", "c"), ("jh", "j"), ("th", "t"), ("dh", "d"), ("ph", "f"), ("bh", "b"), ("sh", "s"),
                 ("w", "v"), ("z", "j"), ("q", "k")):
        r = r.replace(a, b)
    r = re.sub(r"[^a-z]", "", r)
    r = re.sub(r"[aeiouyh]", "", r)
    r = re.sub(r"(.)\1+", r"\1", r)
    return r.replace("np", "mp").replace("nb", "mb")


def skeleton_native(t):
    from indic_transliteration import sanscript
    from indic_transliteration.sanscript import transliterate
    r = transliterate(t, sanscript.DEVANAGARI if DEVA.search(t) else sanscript.BENGALI, sanscript.ITRANS)
    r = r.replace("M", "n").replace(".N", "n").replace("~N", "n").replace("JN", "n").replace("N", "n").lower()
    return _skeleton(r)


def skeleton_english(w):
    w = w.lower().replace("ck", "k").replace("ph", "f").replace("qu", "kv")
    w = re.sub(r"c(?=[eiy])", "s", w)
    w = w.replace("ch", "C").replace("c", "k").replace("C", "c").replace("x", "ks")
    return _skeleton(w)


class Remapper:
    def __init__(self, refs, sessions):
        from .score import equivalents
        self.equivalents, self.refs, self.sessions = equivalents, refs, sessions
        self.vocab = {}
        nw = os.path.join(os.path.dirname(os.path.abspath(__file__)), "native_words.txt")
        self.native = {w.strip() for w in open(nw, encoding="utf-8") if w.strip() and not w.startswith("#")}

    def applies(self, language):
        return language in LANGS

    def _vocab(self, session):
        if session not in self.vocab:
            lang = self.sessions[session]["language"]
            ref = json.load(open(os.path.join(self.refs, session + ".seglst.json"), encoding="utf-8"))
            cnt = collections.Counter(w for x in ref for w in self.equivalents(x["words"].split(), lang) if re.fullmatch(r"[a-z][a-z']{2,}", w))
            v = {}
            for w, _ in cnt.most_common():
                k = skeleton_english(w)
                if len(k) >= 3 and k not in v:
                    v[k] = w
            own = {w for x in ref for w in self.equivalents(x["words"].split(), lang) if DEVA.search(w) or BENG.search(w)}
            self.vocab[session] = (v, self.native | own)
        return self.vocab[session]

    def remap(self, words, session):
        (v, native), out = self._vocab(session), []
        for t in words:
            if (DEVA.search(t) or BENG.search(t)) and t not in native:
                k = skeleton_native(t)
                e = v.get(k) or (v.get(k[:-1]) if k.endswith("g") else None) or v.get(k + "g")
                if e and len(k) >= 3:
                    out.append(e)
                    continue
            out.append(t)
        return out
