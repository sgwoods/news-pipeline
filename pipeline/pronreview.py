"""Weekly pronunciation review: words the voice may be saying wrong, gathered from a week of files, with proposed
pronunciations.yaml entries.

    ./np pronounce review [DAYS]    the review as Markdown (default 7 days), nothing written

Four detectors, all offline and read-only (no Whisper re-runs, no voicing):
  misheard   names the listen check did not hear as written (listen.recent_names, from data/transcripts/*.json)
  lint       odd tokens speech.lint logged before voicing ("pronunciation: check these ..." in logs/run-*.log)
  prefix     prefix compounds written solid ("pretraining") that the voice's G2P (misaki, used by Kokoro) reads with a
             reduced prefix vowel ("prih-training") while the hyphenated form gets the full one ("pree-training").
             Whisper hears both the same way, so the listen check can't catch these (Steven, 2026-12-12).
  unknown    words misaki has no entry for in the week's spoken text (after pronunciations.yaml): the voice falls back
             to espeak's guess for them.

Each candidate carries where it came from, counts and days, an example sentence, and a proposed entry where one can
be derived (prefix compounds: the hyphenated form), checked against misaki to confirm it changes what the voice says.
The weekly critic email shows the top ten (critic.render). pronunciations.yaml is never written here.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

PREFIXES = ["counter", "inter", "multi", "super", "hyper", "micro", "under", "cross", "semi", "anti", "over", "post",
            "self", "non", "pre", "sub", "out", "mid", "re", "co", "de", "un"]
# not "mis": its short vowel is the usual one ("misconfiguration"), and misaki's hyphenated form says "miz"
STRESS = "ˈˌ"
SUFFIXES = ["ing", "ed", "es", "s", "d", "er", "ers"]


def stems(word: str) -> list:
    """WORD and the plain stems it may be an inflection of: relies/relied -> rely, ranking -> rank, trained -> train."""
    w = word.lower()
    out = [w]
    for s in ("ies", "ied"):
        if w.endswith(s) and len(w) > 4:
            out.append(w[:-3] + "y")
    for s in SUFFIXES:
        if w.endswith(s) and len(w) - len(s) >= 3:
            stem = w[: -len(s)]
            out.append(stem)
            if s in ("ing", "ed", "er", "ers"):
                out.append(stem + "e")
    return out
_WORD = re.compile(r"(?<![\w'’-])[A-Za-z][A-Za-z'’-]*[A-Za-z](?![\w-])")
_SOLID = re.compile(r"(?<![\w'’-])[A-Za-z]{5,}(?![\w'’-])")          # no hyphen, no apostrophe: "pretraining"
_MARKUP = re.compile(r"\[([^\]]+)\]\(/[^)]*/\)")                     # [Hwang](/hwɑŋ/): already given phonemes
_HEADER = re.compile(r"^\[[^\]]*\]\s*$", re.M)                       # [Story 1] section labels
DETECTORS = ("misheard", "lint", "prefix", "unknown")


# ---------------------------------------------------------------- misaki (the voice's G2P)
class Phonemizer:
    """misaki's English G2P as Kokoro sets it up, without the espeak fallback, so unknown words show as None.
    The espeak fallback (if installed) gives the voice's guess for those, for display only."""

    def __init__(self, british: bool = False):
        from misaki import en
        self.g2p = en.G2P(trf=False, british=british, fallback=None)
        self.golds = self.g2p.lexicon.golds
        self.silvers = self.g2p.lexicon.silvers
        try:
            from misaki import espeak
            self.fallback = espeak.EspeakFallback(british=british)
        except Exception:  # noqa: BLE001 - display only
            self.fallback = None
        self._cache = {}

    def __call__(self, word: str) -> str | None:
        """Phonemes for one word ('' never; None when misaki has no entry for some part of it)."""
        if word not in self._cache:
            try:
                ps, toks = self.g2p(word)
            except Exception:  # noqa: BLE001
                ps, toks = "❓", []
            bad = "❓" in (ps or "") or any(t.phonemes is None for t in toks) or not ps
            self._cache[word] = None if bad else ps
        return self._cache[word]

    def known(self, word: str) -> bool:
        w = word.lower()
        return w in self.golds or w in self.silvers

    def gold(self, word: str) -> bool:
        """In misaki's hand-checked dictionary, directly or as a plain inflection of an entry there."""
        return any(s in self.golds for s in stems(word))

    def lexical(self, word: str) -> bool:
        """In misaki's dictionaries (hand-checked or derived), directly or as an inflection."""
        return any(s in self.golds or s in self.silvers for s in stems(word))

    def guess(self, word: str) -> str:
        """What the voice falls back to for an unknown word (espeak), '' if unavailable."""
        if not self.fallback:
            return ""
        try:
            from misaki.en import MToken
            ps, _ = self.fallback(MToken(text=word, tag="NNP", whitespace=""))
            return ps or ""
        except Exception:  # noqa: BLE001
            return ""


_PH_MARKUP = re.compile(r"\[[^\]]*\]\(/([^)]*)/\)")
_ACRO_KEY = re.compile(r"[A-Z][A-Z0-9]{1,5}s?")
_LETTER_TOKEN = re.compile(r"[A-Z][a-z]?s?|\[[^\]]*\]\(/[^)]*/\)")
_STRESS = re.compile(r"[ˈˌ\s\-]")


class Speaker:
    """What the voice says, with Kokoro's espeak fallback for words misaki doesn't know (Phonemizer leaves those
    None). Inline phonemes "[x](/.../)" are read as written."""

    def __init__(self, british: bool = False):
        from misaki import en
        try:
            from misaki import espeak
            fb = espeak.EspeakFallback(british=british)
        except Exception:  # noqa: BLE001 - without espeak an unknown word is silent, which still shows as a mismatch
            fb = None
        self.g2p = en.G2P(trf=False, british=british, fallback=fb)

    def __call__(self, text: str) -> str:
        try:
            return self.g2p(text)[0] or ""
        except Exception:  # noqa: BLE001
            return ""


def letter_names(word: str, say) -> str:
    """The acronym said letter by letter ("API" -> A, P, I; "APIs" -> A, P, I + z), stress removed."""
    plural = word.endswith("s") and word[:-1].isupper()
    core = word[:-1] if plural else word
    out = "".join(_STRESS.sub("", say(f"{c}.")) if c.isalpha() else _STRESS.sub("", say(c)) for c in core)
    return out + (plural_ending(out) if plural else "")


def plural_ending(ps: str) -> str:
    """"-s" after a letter name: "Fs" -> s, "Xs"/"Ss"/"Hs" -> ɪz, otherwise z."""
    if ps.endswith(("s", "ʧ", "ks")):
        return "ɪz"
    return "s" if ps.endswith(("f", "t", "k", "p")) else "z"


def letter_entry(word: str, say) -> str:
    """A pronunciations.yaml value that says `word` letter by letter (the fix lint_table proposes): A as [Ay](/ˈA/),
    a plural's last letter with inline phonemes ("GPUs" -> "G P [Us](/juz/)")."""
    plural = word.endswith("s") and word[:-1].isupper()
    core = word[:-1] if plural else word
    toks = ["[Ay](/ˈA/)" if c == "A" else c for c in core]
    if plural:
        last = letter_names(core[-1], say)
        toks[-1] = f"[{core[-1]}s](/ˈ{last}{plural_ending(last)}/)"
    return " ".join(toks)


def lint_table(table: dict, say) -> list:
    """Acronym entries in pronunciations.yaml whose respelling the voice does not say as the acronym's letters (12-19:
    "API: Ay P I" was spoken "I P I": bare "Ay" is not in misaki and the espeak fallback reads it "eye"; Steven:
    "watch for these on acronyms"). Only entries spelled letter by letter are checked: key like "API"/"APIs", value
    made of single letters, "Ay" and inline phonemes. `say` is a Speaker. -> [{key, value, said, expected}]."""
    out = []
    for key, value in (table or {}).items():
        if not isinstance(value, str) or not _ACRO_KEY.fullmatch(str(key)):
            continue
        toks = value.split()
        if not toks or not all(_LETTER_TOKEN.fullmatch(t) for t in toks):
            continue                                       # a word respelling ("nay-ko"): tuned by ear
        said = "".join(_STRESS.sub("", m.group(1)) if (m := _PH_MARKUP.fullmatch(t)) else _STRESS.sub("", say(t))
                       for t in toks)
        expected = letter_names(str(key), say)
        if said != expected:
            out.append({"key": str(key), "value": value, "said": said, "expected": expected,
                        "proposed": letter_entry(str(key), say)})
    return out


def _plain(ps: str) -> str:
    return "".join(c for c in ps if c not in STRESS)


def _match_case(src: str, out: str) -> str:
    return out[0].upper() + out[1:] if src[:1].isupper() else out


def prefix_check(word: str, ph) -> dict | None:
    """A solid prefix compound the voice reads with the prefix changed (vowel), compared with 'prefix-rest'.
    Flags only when: the rest is a word misaki knows (3+ letters), the solid word is not in misaki's hand-checked
    dictionary (so "prevent", "present", "research" are left alone), both forms end in the rest's phonemes, and the
    prefix parts differ in more than stress. The solid word must itself be a dictionary word (or an inflection of
    one), so names that merely start like a prefix ("Decart") are left to the other checks.
    -> {prefix, rest, solid, hyphenated, proposed} or None."""
    w = word.lower()
    if ph.gold(w) or not ph.lexical(w):
        return None
    for p in PREFIXES:
        if not w.startswith(p) or len(w) - len(p) < 3:
            continue
        rest = w[len(p):]
        if not ph.known(rest):
            continue
        solid, hyph, r = ph(w), ph(f"{p}-{rest}"), ph(rest)
        if not (solid and hyph and r):
            continue
        s, h, rr = _plain(solid), _plain(hyph), _plain(r)
        if not (s.endswith(rr) and h.endswith(rr)):
            continue                                    # the rest changes too ("reinvent"): not a prefix problem
        if s[: len(s) - len(rr)] == h[: len(h) - len(rr)]:
            continue                                    # stress only ("postwar", "nonprofit", "cooperate")
        return {"prefix": p, "rest": rest, "solid": solid, "hyphenated": hyph,
                "proposed": _match_case(word, f"{word[:len(p)]}-{word[len(p):]}")}
    return None


# ---------------------------------------------------------------- the week's files
def _days(end: str, days: int) -> list:
    e = dt.date.fromisoformat(end)
    return [(e - dt.timedelta(days=i)).isoformat() for i in range(days)][::-1]


def spoken_texts(root: Path, cfg: dict, day_list: list) -> list:
    """[(day, label, text)] for every spoken text of those days: the briefing, its takes variant, the deep dive and
    the company edition (what the voice read, pronunciations.yaml already applied)."""
    bdir = root / ((cfg or {}).get("paths") or {}).get("briefings", "briefings")
    out = []
    for d in day_list:
        for label, p in (("briefing", bdir / f"{d}.spoken.txt"), ("takes", bdir / f"{d}.spoken-takes.txt"),
                         ("deep dive", bdir / "deepdives" / f"{d}.spoken.txt"),
                         ("company", root / "data" / "confidential" / "company" / "editions" / f"{d}.spoken.txt")):
            try:
                out.append((d, label, p.read_text("utf-8")))
            except OSError:
                continue
    return out


def _clean(text: str, keep_markup: bool = False) -> str:
    """Without section labels; words given as phonemes ([Hwang](/hwɑŋ/)) dropped, or kept as the word for examples."""
    return _HEADER.sub("", _MARKUP.sub(r"\1" if keep_markup else "", text))


def lint_tokens(root: Path, day_list: list) -> dict:
    """speech.lint's tokens from the run logs of those days (same source as ./np pronounce lint): {word: {n, days}}."""
    want = {d.replace("-", "") for d in day_list}
    out = {}
    for p in sorted((root / "logs").glob("run-*.log")):
        stamp = p.stem[4:12]
        if stamp not in want:
            continue
        day = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:]}"
        for ln in p.read_text("utf-8", errors="replace").splitlines():
            if "pronunciation: check these" in ln:
                for w in ln.split("yaml:", 1)[-1].split(","):
                    w = w.strip()
                    if w:
                        e = out.setdefault(w, {"n": 0, "days": []})
                        e["n"] += 1
                        if day not in e["days"]:
                            e["days"].append(day)
    return out


def example(texts: list, word: str, day: str = "") -> str:
    """The first sentence (shortened) that has WORD, from DAY's texts first."""
    pat = re.compile(r"(?<![\w-])" + re.escape(word) + r"(?![\w])", re.I)
    for d, _l, t in sorted(texts, key=lambda x: x[0] != day):
        t = _clean(t, keep_markup=True)
        m = pat.search(t)
        if m:
            a = max(t.rfind(". ", 0, m.start()), t.rfind("\n", 0, m.start()))
            b = min([i for i in (t.find(". ", m.end()), t.find("\n", m.end())) if i >= 0] or [len(t)])
            s = " ".join(t[a + 1: b + 1].split())
            if len(s) > 160:
                i = s.lower().find(word.lower())
                s = ("…" if i > 70 else "") + s[max(0, i - 70): i + 80].strip() + "…"
            return s
    return ""


# ---------------------------------------------------------------- the review
def build(root: Path, cfg: dict | None = None, days: int = 7, end: str | None = None, ph=None) -> dict:
    """-> {end, days, misaki, error, counts, candidates: [{word, sources, n, days, example, heard, proposed, entry,
    changes, before, after, guess, note, forms?}]} ranked: a ready fix first, then most detectors, days, count."""
    from . import listen, speech
    cfg = cfg or {}
    end = end or dt.date.today().isoformat()
    day_list = _days(end, days)
    texts = spoken_texts(root, cfg, day_list)
    try:
        table = speech.load_table(root)
    except Exception:  # noqa: BLE001
        table = {}
    cands = {}

    def add(word, src, n, ds, **kw):
        e = cands.setdefault(word.lower(), {"word": word, "sources": [], "n": 0, "days": [], "example": "", "heard": "",
                                            "proposed": "", "entry": False, "changes": None, "before": "", "after": "",
                                            "guess": "", "note": ""})
        if src not in e["sources"]:
            e["sources"].append(src)
        e["n"] = max(e["n"], n)
        e["days"] = sorted(set(e["days"]) | set(ds))
        for k, v in kw.items():
            if v and not e.get(k):
                e[k] = v
        return e

    # a. names the listener did not hear as written
    for x in listen.recent_names(root, days):
        ds = [d for d in x.get("days", []) if d in day_list]
        if ds:
            add(x["word"], "misheard", len(ds), ds, heard=x.get("heard", ""), entry=bool(x.get("entry")),
                note="has an entry: tune it" if x.get("entry") else "")
    # b. speech.lint tokens from the run logs
    for w, e in lint_tokens(root, day_list).items():
        add(w, "lint", e["n"], e["days"])

    # c, d. misaki over the spoken text
    rep = {"end": end, "days": days, "misaki": True, "error": "", "texts": len(texts)}
    respelled = {t.lower() for v in table.values() for t in _WORD.findall(_MARKUP.sub("", v))}
    counts_solid, counts_word = {}, {}           # solid: lowercase -> {forms, days, plain}
    for d, _l, t in texts:
        t = _clean(t)
        for m in _SOLID.finditer(t):
            w = m.group(0)
            e = counts_solid.setdefault(w.lower(), {"forms": [], "days": [], "plain": False})
            if w not in e["forms"]:
                e["forms"].append(w)
            e["days"].append(d)
            before = t[: m.start()].rstrip()
            e["plain"] = e["plain"] or w[0].islower() or not before or before[-1] in ".!?:\"“"
        for m in _WORD.finditer(t):
            counts_word.setdefault(m.group(0), []).append(d)
    if texts:
        try:
            ph = ph or Phonemizer(british=str((cfg.get("audio") or {}).get("lang", "a")) == "b")
        except Exception as e:  # noqa: BLE001 - the review still lists the other detectors
            rep.update(misaki=False, error=f"misaki unavailable: {type(e).__name__}: {e}"[:200])
            ph = None
        if ph:
            for low, e in counts_solid.items():
                if not e["plain"]:
                    continue                                 # only ever capitalised mid-sentence: a name ("Decart")
                hit = prefix_check(low, ph)
                if hit:
                    forms = sorted(e["forms"], key=lambda f: (f != low, f))
                    c = add(forms[0], "prefix", len(e["days"]), e["days"], proposed=_match_case(forms[0], hit["proposed"]),
                            before=hit["solid"], after=hit["hyphenated"])
                    c["forms"] = forms                       # pronunciations.yaml is case-sensitive: one entry per form
            for w, ds in counts_word.items():
                if w.lower() in respelled or w.lower().strip("'’") in respelled:
                    continue                                 # a respelling from pronunciations.yaml: tuned by ear
                if ph(w) is None:
                    add(w, "unknown", len(ds), ds, guess=ph.guess(w))
            for e in cands.values():                         # does the proposed entry change what the voice says?
                if e["proposed"]:
                    e["before"] = e["before"] or (ph(e["word"]) or "")
                    e["after"] = ph(e["proposed"]) or ""
                    e["changes"] = bool(e["after"]) and e["after"] != e["before"]
    for e in cands.values():
        if not e["example"]:
            e["example"] = example(texts, e["word"], e["days"][-1] if e["days"] else "")
        if e["proposed"] and not e["entry"]:
            e["entry"] = e["word"] in table
    ranked = sorted(cands.values(), key=lambda e: (not (e["proposed"] and e["changes"] is not False), -len(e["sources"]),
                                                   -len(e["days"]), -e["n"], e["word"].lower()))
    rep["candidates"] = ranked
    rep["counts"] = {s: sum(1 for e in ranked if s in e["sources"]) for s in DETECTORS}
    return rep


def entry_lines(c: dict) -> list:
    """The proposed pronunciations.yaml lines: one per written form ("pretraining", "Pretraining")."""
    if not c.get("proposed"):
        return []
    forms = c.get("forms") or [c["word"]]
    if len(forms) == 1:
        return [f'{forms[0]}: "{c["proposed"]}"']
    i = c["proposed"].index("-")                                         # the forms differ only in case
    return [f'{f}: "{f[:i]}-{f[i:]}"' for f in forms]


def _cell(s: str) -> str:
    return str(s or "").replace("|", "\\|").replace("\n", " ")


def markdown(report: dict, limit: int = 40) -> str:
    c = report.get("counts") or {}
    head = (f"# Pronunciation review · {report['days']} days to {report['end']}\n\n"
            f"{len(report.get('candidates', []))} candidates from {report.get('texts', 0)} spoken texts: "
            + ", ".join(f"{c.get(s, 0)} {s}" for s in DETECTORS) + ".\n")
    if not report.get("misaki", True):
        head += f"\n**{report.get('error') or 'misaki unavailable'}**: the prefix and unknown-word checks were skipped.\n"
    rows = report.get("candidates", [])[:limit]
    if not rows:
        return head + "\nNothing to review.\n"
    out = [head, "| Word | From | Days | Seen | Heard / voice guess | Proposed entry | Changes voice | Example |",
           "|---|---|---|---|---|---|---|---|"]
    for x in rows:
        heard = x["heard"] and f"heard “{x['heard']}”" or (x["guess"] and f"/{x['guess']}/") or ""
        prop = "<br>".join(entry_lines(x)) or (x["note"] or "")
        chg = "" if x["changes"] is None else (f"yes /{x['before']}/ → /{x['after']}/" if x["changes"] else "NO")
        out.append(f"| {_cell(x['word'])} | {', '.join(x['sources'])} | {len(x['days'])} | {x['n']} | {_cell(heard)} | "
                   f"{_cell(prop)} | {_cell(chg)} | {_cell(x['example'])} |")
    more = len(report.get("candidates", [])) - len(rows)
    tail = [f"\n…and {more} more." if more > 0 else "",
            "\nProposed entries are for pronunciations.yaml (applied in production; test with ./np say \"...\"). "
            "Misheard names: audition before adding a respelling."]
    return "\n".join(out) + "\n" + "\n".join(t for t in tail if t) + "\n"


def main(root: Path, cfg: dict, argv: list) -> int:
    """./np pronounce review [DAYS]: print the review (argv: the words after 'review')."""
    days = int(next((a for a in argv if str(a).isdigit()), 7))
    print(markdown(build(root, cfg, days)))
    return 0
