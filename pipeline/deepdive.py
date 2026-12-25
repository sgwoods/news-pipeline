"""Topical deep dive: a separate ~10-minute explainer episode after the daily briefing, on the day's focal point.

1 pick     Claude reads today's briefing, the past week's headlines and recent deep dives, and decides whether
           anything deserves one (a breakthrough, a controversy, a concept like the "third scaling law", a
           change in trajectory, a story that has matured). It may say no: a weak deep dive is worse than none.
2 write    Claude (web search on) writes the episode from today's sources plus primary documents it finds.
3 check    every source link is checked live and dead ones dropped (fewer than 2 live -> no episode);
           quotation marks survive only around words found in the archived or fetched source text;
           sentences with a $ or % figure found in no source are cut; private names scrubbed; banned
           words/markup fail the episode.
4 publish  briefings/deepdives/<day>.md (show notes + sources), .script.md, .spoken.txt, .mp3; the podcast
           feed lists it as a bonus episode "Deep dive: <title>" right after that day's briefing.

    ./np deepdive [DAY] [--topic "..."] [--force]
config.yaml deepdive: {enabled, max_per_week, minutes, avoid_repeat_days, web, timeout_seconds, max_spoken_words}
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import re
from pathlib import Path

from .archive import append_jsonl, read_jsonl

DIR = "briefings/deepdives"
LOG = "data/deepdives.jsonl"
SECTIONS = ["why_today", "plainly", "evidence", "readings", "so_what", "watch"]
EDITION = "deepdive"    # "special" while pipeline/special.py makes a special edition (its own DIR, LOG and check file)
SPECIAL_OUTRO = ("That's this special edition of the AI Briefing. Every source is linked on its page on the AI Briefing "
                 "web site. The daily briefing is back tomorrow morning.")
OUTRO = ("That's the deep dive, and today's AI Briefing. Every source is linked in the show notes, and the AI Briefing "
         "web page has the written edition, this deep dive and every past episode. The daily briefing is back tomorrow.")


def dcfg(cfg: dict) -> dict:
    return {"enabled": True, "max_per_week": 7, "minutes": 10, "max_minutes": 13, "avoid_repeat_days": 21, "web": True,
            "timeout_seconds": 1800, "technical_themes": list(TECH_THEMES), "hook_days": 7, "prefer_fresh_hook": True, "news_per_week": 2,
            "fallback": True, "drop_broken": True, "explainers_ahead": 3, "candidates": 8, "advance_retries": 1,
            "max_spoken_words": 1700, **(cfg.get("deepdive") or {})}


# Technical explainers for investors and business people (Steven, 2026-10-31): the pick prompt keeps one such
# candidate in every day's suggestions, and the writer gets this brief for kind "technical".
TECH_THEMES = ("world models", "robotics and sim-to-real", "scaling laws: pre-training, post-training and the third "
               "(test-time compute)", "reasoning and reinforcement learning", "surprising capability results and how to read them",
               "architectures and efficiency (mixture of experts, distillation, long context)", "evals and benchmarks")
TECH_BRIEF = (" This is a technical explainer for investors and business people: explain the mechanism plainly, with one "
              "analogy a non-engineer will remember, no equations or jargon left undefined; separate what was demonstrated from what "
              "is extrapolated; and end on what it changes in what can be built, what it costs to serve, and where a seed or Series A "
              "company could have an edge or be exposed.")


def angle_for(pick: dict) -> str:
    a = pick.get("angle", "")
    tech = (pick.get("kind") or "").lower() == "technical"
    return a + TECH_BRIEF if tech and TECH_BRIEF.strip() not in a else a


# ---------- "why today" (quality push 12-15, item 13): 4 of 7 dives opened on months-old events ----------
EVERGREEN = ("EVERGREEN: nothing that makes this the moment happened in the past {days} days. Say so in the first "
             "sentence (for example \"This one is an explainer rather than this week's news.\"), and never present an "
             "older event as new.")
_MONTHS = ("january february march april may june july august september october november december").split()


def _date(x) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(x or "")[:10])
    except ValueError:
        return None


def hook_age(item: dict, day: str) -> int | None:
    """Days from the event that makes ITEM topical (its hook_date, else the day it was suggested) to DAY."""
    d = _date(item.get("hook_date")) or _date(item.get("source_day"))
    return (dt.date.fromisoformat(day) - d).days if d else None


def is_evergreen(item: dict, day: str, days: int = 7) -> bool:
    """No hook within DAYS of DAY: the pick prompt said so, or the hook (or suggestion) is older than that."""
    if item.get("evergreen") and not item.get("hook_date"):
        return True
    age = hook_age(item, day)
    return age is not None and age > days


def why_today_for(item: dict, day: str, days: int = 7) -> tuple:
    """-> (the WHY TODAY line for the writer, evergreen?). A fresh hook carries its date so the episode opens on it."""
    why = str(item.get("why_today") or "").strip()
    if is_evergreen(item, day, days):
        return ((why + " " if why else "") + EVERGREEN.format(days=days)), True
    hd = _date(item.get("hook_date"))
    return (why + (f" (The hook is dated {hd.isoformat()}: open on it, with its date.)" if hd else "")).strip(), False


def stale_opening(text: str, day: str, days: int = 7) -> str:
    """The first two sentences of a why-today passage name a date older than DAYS ("In July, ...", "On October 20,
    ...") -> that phrase, else ''. Measured, not rewritten: the writer prompt is what changes the opening."""
    d0 = dt.date.fromisoformat(day)
    head = " ".join(re.split(r"(?<=[.!?])\s+", text.strip())[:2])
    for m in re.finditer(r"\b(?:[Oo]n|[Ii]n|[Ss]ince|[Bb]y|[Ll]ast)\s+(" + "|".join(_MONTHS) + r")(?:\s+(\d{1,2}|[a-z]+))?",
                         head, re.I):
        mon = _MONTHS.index(m.group(1).lower()) + 1
        dd = int(m.group(2)) if (m.group(2) or "").isdigit() and 1 <= int(m.group(2)) <= 31 else None
        year = d0.year if (mon, dd or 1) <= (d0.month, d0.day) else d0.year - 1
        try:
            when = dt.date(year, mon, dd or 1)
        except ValueError:
            continue
        latest = when if dd else (dt.date(year + (mon == 12), mon % 12 + 1, 1) - dt.timedelta(days=1))
        if (d0 - min(latest, d0)).days > days:
            return m.group(0)
    return ""


# ---------- the weekly flagship (Steven, 2026-10-27): Saturday's deep dive as a two-voice, ~22-minute episode ----------
def fcfg(cfg: dict) -> dict:
    return {"enabled": True, "weekday": 5, "minutes": 22, "max_minutes": 26, "host_name": "Bella",
            "sceptic_name": "Michael", "sceptic_voice": "am_michael", "max_spoken_words": 3300,   # 22 min at ~150 wpm
            **(dcfg(cfg).get("flagship") or {})}


def icfg(cfg: dict) -> dict:
    """Sceptic interjections in the daily dive (Steven, 2026-12-10: the Saturday two-voice format, in small doses):
    in the listed sections the briefing's host breaks in two or three times with the question a careful listener
    would ask, and the dive's host answers. Same voices, same checks as the flagship."""
    return {"enabled": True, "sections": ["evidence", "readings"], "turns": "two or three",
            **(dcfg(cfg).get("interjections") or {})}


INTERJECTIONS = (
    "\nInterjections: in the sections {sections}, write a short exchange instead of one passage. {sceptic}, the "
    "briefing's host, breaks in {turns} times with the question a careful listener would ask: he asks for the evidence, "
    "names what is self-reported, presses on the weakest step; {host} answers and carries the section. He is fair, "
    "not contrarian for its own sake, and concedes when the evidence holds. One to four sentences per turn; "
    "names are rare: at most twice in the whole exchange, only as the first word of a turn (\"{host}, ...\"), never "
    "in the middle or at the end of a sentence (12-21: \"That establishes identity, Michael, not an off switch\" "
    "sounded wrong read aloud). Return those sections as \"turns\" "
    "([{{\"section\": \"evidence\", \"speaker\": \"host\", \"text\": \"...\"}}, {{\"section\": \"evidence\", "
    "\"speaker\": \"sceptic\", \"text\": \"...\"}}, ...]) and leave them out of \"sections\"; every other section "
    "stays a single passage by {host}.\n")


def interjection_text(cfg: dict) -> str:
    """The prompt block for the daily dive, or "" when interjections are off."""
    ic, f = icfg(cfg), fcfg(cfg)
    secs = [s for s in ic.get("sections") or [] if s in SECTIONS]
    if not ic.get("enabled") or not secs:
        return ""
    return INTERJECTIONS.format(sections=" and ".join(f'"{s}"' for s in secs), sceptic=f["sceptic_name"],
                                host=f["host_name"], turns=ic.get("turns", "two or three"))


def with_turns(sections: list, turns: list, allowed: list) -> list:
    """Daily dive: replace each allowed section that came back as turns ("evidence" -> "evidence~host",
    "evidence~sceptic", ...); a section with no turns keeps its passage. Section order is kept."""
    by_sec = {}
    for t in turns or []:
        if isinstance(t, dict) and t.get("section") in allowed and t.get("speaker") in ("host", "sceptic") \
                and str(t.get("text", "")).strip():
            by_sec.setdefault(t["section"], []).append((f"{t['section']}~{t['speaker']}", str(t["text"]).strip()))
    have = {s for s, _ in sections}
    out = []
    for sid in SECTIONS:
        if sid in by_sec and len(by_sec[sid]) >= 2 and any(n.endswith("~sceptic") for n, _ in by_sec[sid]):
            out.extend(by_sec[sid])
        elif sid in have:
            out.append(next(x for x in sections if x[0] == sid))
    return out


def is_flagship(cfg: dict, day: str) -> bool:
    f = fcfg(cfg)
    return bool(f["enabled"]) and dt.date.fromisoformat(day).weekday() == int(f["weekday"])


def base_section(name: str) -> str:
    """'evidence~sceptic' -> 'evidence' (a flagship turn); a normal section name is returned as is."""
    return name.split("~", 1)[0]


def flagship_opener(day: str, title: str, cfg: dict) -> str:
    f, a = fcfg(cfg), cfg.get("audio") or {}
    d = dt.date.fromisoformat(day)
    prev = a.get("host_name") or ""
    thanks = f"Thanks, {prev}. " if prev else ""
    return (f"{thanks}This is the AI Briefing weekly deep dive for {d.strftime('%A, %B')} {d.day}: {title.rstrip('.')}. "
            f"I'm {f['host_name']}, and with me is {f['sceptic_name']}, whose job this week is to push back. "
            "Like the briefing, it is written and read by AI, from public sources.")


def dive_opener(day: str, title: str, cfg: dict, flag: bool, parts: list) -> str:
    """The dive's opening line: the flagship's two-voice opener on the weekly flagship only; any other dive (daily,
    with or without the sceptic's interjections) says "deep dive" and, with interjections, who stays on. Used when the
    dive is written and when it is revoiced (critic 12-19: daily dives revoiced after a fact-check choice opened with
    "This is the AI Briefing weekly deep dive")."""
    if flag:
        return flagship_opener(day, title, cfg)
    first = opener(day, title, cfg.get("audio") or {})
    if any(n.endswith("~sceptic") for n, _ in parts):
        first = first.rstrip() + f" {fcfg(cfg)['sceptic_name']} stays on to test the evidence."
    return first


class _TwoVoices:
    """An engine that voices each part with the host or the sceptic, by the part's name ('...~sceptic'); a modelled
    guest's fictional fan ('modelguest~fan', staging only) gets a stock voice of its own."""
    def __init__(self, host, sceptic, names, fan=None):
        self.host, self.sceptic, self.fan, self.names, self.i = host, sceptic, fan, list(names), 0
        self.name = host.name
        self.voice = "+".join(str(getattr(e, "voice", "")) for e in (host, sceptic, fan) if e is not None)

    def check(self):
        self.host.check()
        self.sceptic.check()
        if self.fan is not None:
            self.fan.check()

    def synth(self, text, path):
        n = self.names[self.i] if self.i < len(self.names) else ""
        self.i += 1
        if n.endswith("~fan") and self.fan is not None:
            return self.fan.synth(text, path)
        return (self.sceptic if n.endswith("~sceptic") else self.host).synth(text, path)


def records(root: Path) -> list:
    return read_jsonl(root / LOG)


def recent(root: Path, day: str, days: int) -> list:
    cut = (dt.date.fromisoformat(day) - dt.timedelta(days=days)).isoformat()
    return [r for r in records(root) if cut <= r.get("day", "") <= day and r.get("status") == "published"]


def outro() -> str:
    return SPECIAL_OUTRO if EDITION == "special" else OUTRO


def opener(day: str, title: str, acfg: dict | None = None) -> str:
    acfg = acfg or {}
    d = dt.date.fromisoformat(day)
    if EDITION == "special":                    # stands alone: no hand-off from the briefing host
        host = acfg.get("deepdive_host") or ""
        return (f"This is an AI Briefing special edition for {d.strftime('%A, %B')} {d.day}: {title.rstrip('.')}."
                + (f" I'm {host}." if host else "") + " Like the daily briefing, it is written and read by AI, from public sources.")
    host, prev = acfg.get("deepdive_host") or "", acfg.get("host_name") or ""
    thanks = f"Thanks, {prev}. " if prev and host else ""
    me = f" I'm {host}." if host else ""
    return (f"{thanks}This is the AI Briefing deep dive for {d.strftime('%A, %B')} {d.day}: {title.rstrip('.')}.{me} "
            "Like the briefing, it is written and read by AI, from public sources.")


# ---------- length budget (weekly critic 12-19, suggestion 4) ----------
# The daily dive aims at ~10 minutes. Over deepdive.max_spoken_words (default 1700, Opener and Outro included,
# Steven's take never counted or cut) the script is trimmed before recording by dropping whole spoken paragraphs of
# the lowest value. Deterministic; never fails the dive: on any error the untrimmed script goes ahead.
_RECAP = re.compile(r"\b(?:to recap|in short|in sum|to sum up|put simply|in other words|the bottom line|"
                    r"so again|once more|as we said|as I said|to be clear|to repeat|that is to say)\b", re.I)
_EXAMPLE = re.compile(r"\b(?:another example|a second example|for another|for instance|similarly|likewise|"
                      r"the same goes for|a similar|another case|think of it (?:like|as))\b", re.I)
_EVIDENCE = re.compile(r"\d|\"|\u201c|\b(?:according to|reported|said|says|wrote|published|filed|found|measured|"
                       r"paper|study|filing|benchmark)\b", re.I)
_ANAPHOR = re.compile(r"^(?:That|This|These|Those|It|Its|So|Which|Then|Here|There|Both|Each|The (?:first|second|"
                      r"same|other))\b")
_SECTION_WEIGHT = {"why_today": 1.0, "plainly": 0.0, "evidence": 2.0, "readings": -0.5, "so_what": 0.0, "watch": 1.0}
_STOP = set("the a an and or but of to in on for with that this is are was were be it its as at by from not "
            "what which who they their there than then so we you i he she has have had can will would could".split())


def _content_words(t: str) -> set:
    return {w for w in re.findall(r"[a-z0-9']+", t.lower()) if w not in _STOP and len(w) > 2}


def trim_to_budget(sections: list, budget: int, fixed_words: int = 0) -> tuple:
    """(sections, dropped): sections [(name, text)] cut to `budget` spoken words (with `fixed_words` for the Opener
    and Outro) by leaving out whole paragraphs, lowest value first. Never cut: the first paragraph of any part (so
    every turn and section keeps its point, and the opening stays), the sceptic's turns, the last paragraph of the
    closing section, anything when the budget is 0. Value: figures, quotes and named sources up; a recap, a second
    example or a paragraph repeating another down; a paragraph the next one refers back to ("That ...") is kept.
    dropped: [(part, words, first words)]. Best effort: it stops when nothing more can go."""
    from .scriptcraft import split_paragraphs
    if not budget or not sections:
        return sections, []
    paras = [[p.strip() for p in re.split(r"\n\s*\n", split_paragraphs(t)) if p.strip()] for _, t in sections]
    total = fixed_words + sum(len(p.split()) for ps in paras for p in ps)
    if total <= budget:
        return sections, []
    last = max(i for i, (n, _) in enumerate(sections) if not n.endswith("~sceptic"))
    words = [_content_words(p) for ps in paras for p in ps]
    cands = []
    k = -1
    for i, ((name, _), ps) in enumerate(zip(sections, paras)):
        for j, p in enumerate(ps):
            k += 1
            if j == 0 or name.endswith("~sceptic") or (i == last and j == len(ps) - 1):
                continue
            mine = words[k]
            overlap = max((len(mine & o) / max(1, min(len(mine), len(o))) for x, o in enumerate(words) if x != k and o),
                          default=0.0)
            v = _SECTION_WEIGHT.get(base_section(name), 0.0)
            v += min(3, len(_EVIDENCE.findall(p))) * 0.7
            v -= 2.0 if _RECAP.search(p) else 0.0
            v -= 1.5 if _EXAMPLE.search(p) else 0.0
            v -= 3.0 * overlap
            v -= 0.1 * j                                        # later in its part, a little less central
            if j + 1 < len(ps) and _ANAPHOR.match(ps[j + 1]):
                v += 3.0                                        # the next paragraph leans on this one
            cands.append((round(v, 3), -i, -j, i, j))
    cands.sort()
    gone = set()
    dropped = []
    for _, _, _, i, j in cands:
        if total <= budget:
            break
        p = paras[i][j]
        gone.add((i, j))
        total -= len(p.split())
        dropped.append((sections[i][0], len(p.split()), " ".join(p.split()[:8])))
    out = [(n, "\n\n".join(p for j, p in enumerate(ps) if (i, j) not in gone))
           for i, ((n, _), ps) in enumerate(zip(sections, paras))]
    if total > budget:                                          # still over: whole exchanges in the two-voice parts
        out, more = _drop_exchanges(out, budget, total)
        dropped += more
    return out, dropped


_CHALLENGE = re.compile(r"\?|\b(?:who (?:measured|checked|tested|says)|evidence|self-reported|independent|verified|"
                        r"audited|proof|shown|weakest|sell|conflict|cherry|caveat|but)\b", re.I)
_CONCEDE = re.compile(r"^(?:Fair enough|That's fair|Fair|Okay|OK|Right|Agreed|Good|Got it)\b", re.I)


def _drop_exchanges(sections: list, budget: int, total: int) -> tuple:
    """Two-voice sections (parts named 'section~speaker'): drop whole exchanges, a turn and the reply after it, so
    the voices still alternate. Never the section's first turn (its point, and the dive's opening), never the
    last exchange of the closing section, and every section keeps at least one exchange (the sceptic stays in
    it). Lowest value first: a concession ("Fair enough") or a reply restating the other turns goes before a turn
    that asks for the evidence."""
    runs = {}                                                   # section -> indices of its turns, in order
    for i, (n, _) in enumerate(sections):
        if "~" in n:
            runs.setdefault(base_section(n), []).append(i)
    if not runs:
        return sections, []
    last_sec = base_section(sections[max(i for i, (n, _) in enumerate(sections) if n not in ("Outro",))][0])
    words = {i: _content_words(t) for i, (_, t) in enumerate(sections)}
    pairs = []
    for sec, idx in runs.items():
        cand = [(idx[k], idx[k + 1]) for k in range(1, len(idx) - 1, 2)]
        if sec == last_sec and cand and idx[-1] == cand[-1][1]:
            cand = cand[:-1]
        if sec == last_sec and cand and len(idx) % 2 == 0:
            cand = cand[:-1]                                    # the closing exchange stays
        for a, b in cand:
            ta, tb = sections[a][1], sections[b][1]
            mine = words[a] | words[b]
            others = set().union(*(w for x, w in words.items() if x not in (a, b)))
            new = len(mine - others) / max(1, len(mine))       # share of words heard nowhere else
            v = _SECTION_WEIGHT.get(sec, 0.0) + 2.0 * new
            v += 2.5 if sections[a][0].endswith("~sceptic") and _CHALLENGE.search(ta) else 0.0   # his substance
            v += min(3, len(_EVIDENCE.findall(ta + " " + tb))) * 0.5
            v -= 1.5 if _CONCEDE.match(ta) or _CONCEDE.match(tb) else 0.0
            v -= 2.0 if _RECAP.search(ta + " " + tb) else 0.0
            v -= 1.0 if _EXAMPLE.search(ta + " " + tb) else 0.0
            pairs.append((round(v, 3), -a, sec, a, b))
    pairs.sort()
    left = {sec: (len(idx) - 1) // 2 for sec, idx in runs.items()}
    gone, dropped = set(), []
    for _, _, sec, a, b in pairs:
        if total <= budget:
            break
        if left[sec] <= 1:
            continue
        left[sec] -= 1
        gone |= {a, b}
        w = len(sections[a][1].split()) + len(sections[b][1].split())
        total -= w
        dropped.append((sections[a][0] + " + reply", w, " ".join(sections[a][1].split()[:8])))
    return [x for i, x in enumerate(sections) if i not in gone], dropped


def budget_trim(sections: list, budget: int, fixed_words: int = 0, log=print) -> tuple:
    """trim_to_budget that can never stop a dive: any error leaves the script as written. (sections, note)."""
    try:
        before = fixed_words + sum(len(t.split()) for _, t in sections)
        out, dropped = trim_to_budget(sections, int(budget or 0), fixed_words)
    except Exception as e:                                       # noqa: BLE001 (trim, don't fail)
        log(f"Deep dive: length trim skipped ({type(e).__name__}: {e}); recording as written")
        return sections, ""
    if not dropped:
        return sections, ""
    after = fixed_words + sum(len(t.split()) for _, t in out)
    note = (f"length: {before} -> {after} spoken words (budget {budget}), left out {len(dropped)} paragraph(s) or exchange(s): "
            + " | ".join(f"{base_section(n)} ({w}w) {s}..." for n, w, s in dropped))
    return out, note


# ---------- context ----------

def _stories(root: Path, day: str) -> list:
    rows = read_jsonl(root / "data" / "stories" / f"{day}.jsonl")
    return rows[-1].get("stories", []) if rows else []


def today_block(root: Path, cfg: dict, day: str) -> tuple:
    """(text for the prompt, numbered stories)."""
    md_file = root / cfg["paths"]["briefings"] / f"{day}.md"
    from .textutil import legacy_top
    md = legacy_top(md_file.read_text("utf-8")) if md_file.exists() else ""
    brief = re.search(r"\*\*The day in brief\.\*\* (.+)", md)
    stories = [s for s in _stories(root, day) if s.get("section") in ("must", "worth")]
    lines = [f"Day in brief: {brief.group(1) if brief else ''}"]
    for n, s in enumerate(stories, 1):
        lines.append(f"[{n}] ({s.get('section')}) {s.get('headline', '')} | sources: {', '.join(s.get('names') or [])}"
                     + (f" | developing, day {s['thread_day']}" if (s.get("thread_day") or 1) > 1 else "")
                     + f"\n    what happened: {s.get('what_happened', '')}\n    evidence check: {s.get('critical_pass', '')}"
                     + (f"\n    our read: {s['editor_view']}" if s.get("editor_view") else ""))
    oq = re.findall(r"^- \*\*(.+?)\*\*", md.split("## Open questions", 1)[1], re.M) if "## Open questions" in md else []
    if oq:
        lines.append("Open questions: " + " | ".join(oq))
    return "\n".join(lines), stories


def week_block(root: Path, day: str) -> str:
    out = []
    d0 = dt.date.fromisoformat(day)
    for i in range(1, 8):
        d = (d0 - dt.timedelta(days=i)).isoformat()
        heads = [("" if s.get("section") == "must" else "(worth knowing) ") + s.get("headline", "")
                 + (f" (developing, day {s['thread_day']})" if (s.get("thread_day") or 1) > 1 else "")
                 for s in _stories(root, d) if s.get("section") in ("must", "worth")]   # 12-20: the whole week, wider
        if heads:
            out.append(f"{d}: " + " | ".join(heads))
    return "\n".join(out) or "(none)"


def material(root: Path, chosen: list, chars: int = 6000) -> tuple:
    """Text of the chosen stories' archived sources -> (prompt text, corpus for checks).
    chosen: [{"headline", "what_happened", "critical_pass", "editor_view", "ids"}]."""
    from .stages import _clean, raw_items
    ids = [i for s in chosen for i in s.get("ids", [])]
    raw = raw_items(root, ids, days=60)
    blocks, corpus = [], []
    for s in chosen:
        blocks.append(f"STORY: {s.get('headline', '')}\nwhat happened: {s.get('what_happened', '')}\n"
                      f"evidence check: {s.get('critical_pass', '')}\nour read: {s.get('editor_view', '')}")
        for i in s.get("ids", []):
            it = raw.get(i)
            if not it:
                continue
            from .stages import PRIVATE_KINDS, web_safe_text   # the writer has web access: no mailbox text
            corpus.append((it.get("text") or "")[:chars] + " " + it.get("title", ""))   # checks only, never sent
            if (it.get("source_kind") or "") in PRIVATE_KINDS or it.get("forwarded"):
                blocks.append(f'<source person="{it.get("person", "")}">\n{web_safe_text(it, chars)}\n</source>')
                continue
            blocks.append(f'<source person="{it.get("person", "")}" url="{it.get("linked_url") or it.get("url", "")}">\n'
                          f"title: {_clean(it.get('title', ''))}\n{_clean(web_safe_text(it, chars))}\n</source>")
    return "\n\n".join(blocks), corpus


# ---------- checks ----------

_FIG = re.compile(r"(?:[$€£]\s?\d[\d,.]*\s?(?:[BMKT]|bn|billion|million|trillion)?|\d[\d,.]*\s?%)")


def _fig_key(f: str) -> str:
    f = f.lower().replace(" ", "").replace(",", "")
    for a, b in (("billion", "b"), ("bn", "b"), ("million", "m"), ("trillion", "t")):
        f = f.replace(a, b)
    return f


def cut_unsourced_figures(text: str, corpus: str) -> tuple:
    """Drop sentences whose $/% figures appear in no source text -> (text, cut sentences)."""
    have = {_fig_key(f) for f in _FIG.findall(corpus)}
    keep, cut = [], []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        figs = [_fig_key(f) for f in _FIG.findall(sent)]
        if figs and any(f not in have for f in figs):
            cut.append(sent)
        else:
            keep.append(sent)
    return " ".join(keep).strip(), cut


_DANGLING = re.compile(r"\b(?:a|an|the|of|to|and|or|with|than|by|for|from|that|which|its|their)\s*[.!?]$", re.I)
_RUN_ON = re.compile(r"\b[a-z]{2,}\s+(?:But|And|So|Yet|The|That|This|It)\s+[a-z]")


def broken_sentence(sent: str) -> bool:
    """A sentence that an automatic cut left without its end ("...a recording, not.") or run into the next one
    ("...not But it matches", 2026-11-01)."""
    s = sent.strip()
    return bool(_DANGLING.search(s) or _RUN_ON.search(s))


def check_script(sections: list, corpus: list, cfg: dict) -> tuple:
    """-> (sections, notes, fatal). Quotes verified, unsourced figures cut, private names scrubbed."""
    from . import stages
    from .audio import banned, spelled_figures
    notes, out = [], []
    hay = " ".join(corpus)
    names = stages.private_names()
    allow = stages.allowed_names(names, [hay])
    for sid, text in sections:
        text = re.sub(r"https?://\S+", "", text).replace("*", "").strip()
        text, removed = stages.verify_quotes(text, corpus)
        if removed:
            notes.append(f"{sid}: {len(removed)} quotation(s) not found in sources, quote marks removed")
        text, cut = cut_unsourced_figures(text, hay)
        if cut:
            notes.append(f"{sid}: {len(cut)} sentence(s) with an unsourced figure cut")
        text, hits = stages.scrub_private(text, names, allow)
        if hits:
            notes.append(f"{sid}: private name(s) removed")
        from .links import strip_disclosures
        text, k = strip_disclosures(text)
        if k:
            notes.append(f"{sid}: {k} board-seat disclosure(s) removed")
        keep, dropped = [], []
        for sent in re.split(r"(?<=[.!?])\s+", text):     # a bad sentence is cut, not the whole episode
            (dropped if (banned(sent) or spelled_figures(sent)) else keep).append(sent)
        if dropped:
            notes.append(f"{sid}: {len(dropped)} sentence(s) cut (markup or a figure in words)")
        broken = [x for x in keep if broken_sentence(x)]
        if broken and dcfg(cfg).get("drop_broken", True):   # 12-19: flagged most days and recorded anyway
            keep = [x for x in keep if x not in broken]
            notes.append(f"{sid}: {len(broken)} sentence(s) cut short, left out: " + " | ".join(b[:120] for b in broken[:3]))
        elif broken:                                     # a cut left a sentence without its end: say so, keep it
            notes.append(f"{sid}: {len(broken)} sentence(s) look cut short, check before recording: "
                         + " | ".join(b[:120] for b in broken[:3]))
        text = " ".join(keep).strip()
        if text:
            out.append((sid, text))
    return out, notes, False


# ---------- queue: suggestions Steven can schedule, reorder or dismiss (dashboard /deep-dives) ----------
QUEUE = "data/deepdive_queue.json"
Q_STATUSES = ("suggested", "queued", "scheduled", "done", "dismissed", "failed")


def load_queue(root: Path) -> list:
    try:
        return json.loads((root / QUEUE).read_text("utf-8")).get("items", [])
    except (OSError, json.JSONDecodeError):
        return []


def save_queue(root: Path, items: list) -> None:
    p = root / QUEUE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"updated": dt.datetime.now().isoformat(timespec="seconds"), "items": items},
                            indent=1, ensure_ascii=False) + "\n", "utf-8")


def _qid(topic: str) -> str:
    import hashlib
    return hashlib.sha1(re.sub(r"[^a-z0-9]+", " ", topic.lower()).strip().encode()).hexdigest()[:8]


def _similar(a: str, b: str) -> bool:
    wa, wb = set(re.findall(r"[a-z0-9]{4,}", a.lower())), set(re.findall(r"[a-z0-9]{4,}", b.lower()))
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


def add_suggestions(root: Path, day: str, cands: list, stories: list, origin: str = "claude") -> list:
    items = load_queue(root)
    added = []
    for c in cands:
        t = str(c.get("topic") or "").strip()
        if not t or any(_similar(t, x["topic"]) for x in items if x["status"] not in ("dismissed",)):
            continue
        nums = [n for n in c.get("story_numbers") or [] if isinstance(n, int) and 1 <= n <= len(stories)]
        it = {"id": _qid(t + day), "topic": t[:120], "kind": c.get("kind", ""), "why_today": str(c.get("why_today", ""))[:300],
              **({"hook_date": _date(c["hook_date"]).isoformat()} if _date(c.get("hook_date")) else {}),
              **({"evergreen": True} if c.get("evergreen") is True else {}),
              "angle": str(c.get("angle", ""))[:ANGLE_MAX], "search_hints": list(c.get("search_hints") or [])[:4],
              "strength": c.get("strength"), "source_day": day, "story_ids": [i for n in nums for i in stories[n - 1].get("ids", [])],
              "story_headlines": [stories[n - 1].get("headline", "") for n in nums], "status": "suggested",
              "origin": origin, "created": dt.datetime.now().isoformat(timespec="seconds")}
        items.append(it)
        added.append(it)
    save_queue(root, items)
    return added


def set_status(root: Path, qid: str, status: str, **extra) -> dict:
    if status not in Q_STATUSES:
        raise ValueError(status)
    items = load_queue(root)
    for it in items:
        if it["id"] == qid:
            it["status"] = status
            if status == "queued":
                it["order"] = max([x.get("order", 0) for x in items if x["status"] == "queued"] + [0]) + 1
            it.update(extra, status_at=dt.datetime.now().isoformat(timespec="seconds"))
            save_queue(root, items)
            return it
    raise KeyError(qid)


def move(root: Path, qid: str, delta: int) -> None:
    items = load_queue(root)
    q = sorted([x for x in items if x["status"] == "queued"], key=lambda x: x.get("order", 0))
    i = next((n for n, x in enumerate(q) if x["id"] == qid), None)
    if i is None:
        return
    j = max(0, min(len(q) - 1, i + delta))
    q[i], q[j] = q[j], q[i]
    for n, x in enumerate(q, 1):
        x["order"] = n
    save_queue(root, items)


def move_to(root: Path, qid: str, pos: int) -> None:
    """Put a topic at position POS (1 = next to air) in Up next; a suggested topic is queued there."""
    items = load_queue(root)
    it = next((x for x in items if x["id"] == qid), None)
    if not it:
        raise KeyError(qid)
    if it["status"] != "queued":
        it["status"], it["status_at"] = "queued", dt.datetime.now().isoformat(timespec="seconds")
    q = sorted([x for x in items if x["status"] == "queued" and x is not it], key=lambda x: x.get("order", 0))
    pos = max(1, min(len(q) + 1, int(pos)))
    q.insert(pos - 1, it)
    it.pop("auto", None)                         # placed by Steven now
    for n, x in enumerate(q, 1):
        x["order"] = n
    save_queue(root, items)


TAKE_MAX = 800
ANGLE_MAX = 1000             # the brief for the editor (the item's angle), editable on every open topic (12-13)
HINTS_MAX = 6
BRIEF_STATUSES = ("suggested", "queued", "scheduled")


def set_brief(root: Path, qid: str, text: str, search_hints=None) -> dict:
    """Steven's brief for the editor on a suggested, queued or scheduled topic (Steven, 12-13): it replaces the item's
    angle, which the writer gets through angle_for(). '' puts the topic back as the angle. search_hints (a list, or
    a string split on ';' or new lines) replace the item's hints when given; None leaves them as they are."""
    from .takes import tidy
    items = load_queue(root)
    it = next((x for x in items if x["id"] == qid), None)
    if not it:
        raise KeyError(qid)
    if it["status"] not in BRIEF_STATUSES:
        raise ValueError(f"{qid} is {it['status']}: its brief can no longer change")
    text = tidy(text)[:ANGLE_MAX]
    it["angle"] = text or it["topic"]
    if text:
        it.update(brief_at=dt.datetime.now().isoformat(timespec="seconds"), brief_by="steven")
    else:
        it.pop("brief_at", None)
        it.pop("brief_by", None)
    if search_hints is not None:
        raw = re.split(r"[;\n]+", search_hints) if isinstance(search_hints, str) else list(search_hints)
        it["search_hints"] = [h for h in (tidy(str(x))[:200] for x in raw) if h][:HINTS_MAX]
    save_queue(root, items)
    return it


def brief_of(item: dict) -> str:
    """The brief as shown to Steven: the angle, unless it only repeats the topic."""
    a = str(item.get("angle") or "").strip()
    return "" if a == str(item.get("topic") or "").strip() else a


def set_take(root: Path, qid: str, text: str) -> dict:
    """Steven's own words on a topic (verbatim, read as "Steven's take" after the deep dive when it airs). '' clears."""
    from .takes import tidy
    items = load_queue(root)
    it = next((x for x in items if x["id"] == qid), None)
    if not it:
        raise KeyError(qid)
    text = tidy(text)[:TAKE_MAX]
    if text:
        it.update(take=text, take_at=dt.datetime.now().isoformat(timespec="seconds"))
    else:
        it.pop("take", None)
        it.pop("take_at", None)
    save_queue(root, items)
    return it


def take_part(item: dict, cfg: dict, log=print) -> tuple | None:
    """("steven_take", spoken text) for the deep dive, or None (no take, or held by the same privacy check as takes)."""
    from . import takes
    text = str(item.get("take") or "").strip()
    if not text:
        return None
    why = takes.problems(text, cfg)
    if why:
        log(f"Deep dive: your take was held back ({'; '.join(why)}); it stays private")
        return None
    return ("steven_take", f"Here's {takes.LABEL}. {text}")


def add_manual(root: Path, topic: str, angle: str = "", day: str = "") -> dict:
    day = day or dt.date.today().isoformat()
    it = add_suggestions(root, day, [{"topic": topic, "angle": angle or topic, "kind": "concept",
                                      "why_today": "Chosen by the editor.", "strength": 5}], [], origin="steven")
    return set_status(root, it[0]["id"], "queued") if it else {}


def snapshot(root: Path) -> list:
    """What the email queue page shows: Up next in order, then the strongest recent suggestions."""
    items = load_queue(root)
    up = sorted([x for x in items if x["status"] == "queued"], key=lambda x: x.get("order", 0))
    sugg = sorted([x for x in items if x["status"] == "suggested"],
                  key=lambda x: (x.get("source_day", ""), x.get("strength") or 0), reverse=True)[:10]
    return [{"id": x["id"], "topic": x["topic"], "status": x["status"],
             "why": (x.get("why_today") or "")[:200], "take": x.get("take", ""), "by": x.get("suggested_by", ""),
             "brief": brief_of(x)}
            for x in up + sugg]


READER_STATE = "data/state/dd-suggestions.json"


def pull_reader_suggestions(root: Path, cfg: dict, log=print) -> int:
    """Readers' ideas from the mail script's suggestions tab (v0.2.29) -> queue items with origin "reader" and
    "suggested_by" (the name they gave, else "a reader"). Addresses stay in data/, never in output. -> how many new."""
    from .mailer import call
    try:
        rows = call(cfg, "suggestions").get("suggestions") or []
    except Exception as e:  # noqa: BLE001
        log(f"reader suggestions: not read ({e})")
        return 0
    try:
        seen = set(json.loads((root / READER_STATE).read_text("utf-8")).get("seen", []))
    except (OSError, json.JSONDecodeError):
        seen = set()
    n = 0
    day = dt.date.today().isoformat()
    for r in sorted(rows, key=lambda r: str(r.get("at", ""))):
        key = f"{r.get('at', '')}|{r.get('email', '')}|{r.get('topic', '')}"[:300]
        topic = str(r.get("topic") or "").strip()
        if key in seen or len(topic) < 6:
            continue
        seen.add(key)
        name = re.sub(r"\s+", " ", str(r.get("name") or "")).strip()[:40]
        by = name or "a reader"
        added = add_suggestions(root, day, [{"topic": topic[:120], "kind": "concept", "angle": str(r.get("why") or "")[:400] or topic,
                                             "why_today": f"Suggested by {by}." + (f" {str(r.get('why') or '')[:200]}" if r.get("why") else ""),
                                             "strength": 3}], [], origin="reader")
        for it in added:
            items = load_queue(root)
            for x in items:
                if x["id"] == it["id"]:
                    x["suggested_by"] = by
                    x["suggested_email"] = str(r.get("email") or "")      # private: the queue file only
                    x["suggested_at"] = str(r.get("at") or "")
            save_queue(root, items)
            n += 1
    p = root / READER_STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"seen": sorted(seen)[-2000:]}), "utf-8")
    if n:
        log(f"reader suggestions: {n} new")
    return n


REMOTE_STATE = "data/state/dd-actions.json"


def apply_remote(root: Path, cfg: dict, log=print) -> int:
    """Apply Steven's clicks on the email queue page (Make next, up/down, dismiss, suggest, take, brief, not relevant)
    -> how many."""
    from .mailer import call
    try:
        pull_reader_suggestions(root, cfg, log)
    except Exception as e:  # noqa: BLE001
        log(f"reader suggestions skipped: {e}"[:160])
    try:
        acts = call(cfg, "ddactions").get("actions") or []
    except Exception as e:  # noqa: BLE001
        log(f"deep-dive queue page: not read ({e})")
        return 0
    try:
        last = json.loads((root / REMOTE_STATE).read_text("utf-8")).get("last", "")
    except (OSError, json.JSONDecodeError):
        last = ""
    n = 0
    for a in sorted(acts, key=lambda a: a.get("at", "")):
        if a.get("at", "") <= last:
            continue
        op, qid = a.get("op"), str(a.get("id") or "")
        try:
            if op == "next":
                move_to(root, qid, 1)
            elif op in ("up", "down"):
                move(root, qid, -1 if op == "up" else 1)
            elif op == "dismiss":
                set_status(root, qid, "dismissed")
            elif op == "queue":
                if next((x for x in load_queue(root) if x["id"] == qid), {}).get("status") != "queued":
                    set_status(root, qid, "queued")
            elif op == "take":
                set_take(root, qid, str(a.get("angle") or ""))
            elif op == "brief":                  # the brief for the editor (12-13): the "angle" column carries it
                set_brief(root, qid, str(a.get("angle") or ""))
            elif op == "irrelevant":             # "not relevant" (12-14): the "angle" column carries his why
                from . import notrelevant        # "m-<id>": a watchlist mention, hidden; else a suggestion, dismissed
                notrelevant.mark(root, qid, str(a.get("angle") or ""), via="email", fallback=str(a.get("topic") or ""))
            elif op == "add" and str(a.get("topic") or "").strip():
                add_manual(root, str(a["topic"]).strip()[:200], str(a.get("angle") or "").strip()[:ANGLE_MAX])
            n += 1
        except (KeyError, ValueError):
            pass
        last = a.get("at", last)
    p = root / REMOTE_STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"last": last}) + "\n", "utf-8")
    if n:
        log(f"Deep-dive queue: applied {n} change(s) from your email page")
    return n


def queued(root: Path) -> list:
    return sorted([x for x in load_queue(root) if x["status"] == "queued"], key=lambda x: x.get("order", 0))


def scheduled_for(root: Path, day: str) -> dict | None:
    return next((x for x in load_queue(root) if x["status"] == "scheduled" and x.get("for_day") == day), None)


def _has_sources(out) -> bool:
    return isinstance(out, dict) and any(isinstance(x, dict) and str(x.get("url", "")).startswith("http")
                                         for x in out.get("sources") or [])


def _keep_raw(root: Path, day: str, out) -> None:
    """The writer's answer when it carried no sources, for diagnosis (data/deepdives/raw/, private, local)."""
    try:
        d = root / "data" / "deepdives" / "raw"
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{day}-{dt.datetime.now():%H%M%S}.json").write_text(json.dumps(out, indent=1, default=str)[:400000], "utf-8")
    except Exception:  # noqa: BLE001
        pass


def _backend(cfg: dict, web: bool):
    from . import llm as llmmod
    b = llmmod.for_stage(cfg, "deepdive")
    if isinstance(b, llmmod.ClaudeCode):
        b.web = web
        b.timeout = max(b.timeout, int(dcfg(cfg)["timeout_seconds"]))
    b.check()
    return b


def suggest(root: Path, cfg: dict, day: str, llm=None, log=print) -> dict:
    """Ask for today's candidates and add the new ones to the queue -> {"added", "best", "stories"}."""
    from . import stages
    today, stories = today_block(root, cfg, day)
    if not stories:
        return {"added": [], "best": None, "stories": []}
    persp = (root / cfg["paths"]["perspective"]).read_text("utf-8")
    system, _ = stages.system_prompt(persp)
    tmpl, _ = stages.prompt("deepdive_pick")
    past = recent(root, day, int(dcfg(cfg)["avoid_repeat_days"]))
    waiting = [x["topic"] for x in load_queue(root) if x["status"] in ("suggested", "queued", "scheduled")]
    from .notrelevant import suggestion_block
    out = stages._ask(llm or _backend(cfg, False), system,
                      tmpl.replace("{{today}}", today).replace("{{week}}", week_block(root, day))
                      .replace("{{recent}}", "\n".join(f"{r['day']}: {r.get('title', '')}" for r in past) or "(none)")
                      .replace("{{queue}}", "\n".join(waiting) or "(none)")
                      .replace("{{themes}}", "; ".join(dcfg(cfg)["technical_themes"]))
                      .replace("{{not_relevant}}", suggestion_block(root, 20)), 2500)   # Steven's marks (12-14)
    cands = [c for c in out.get("candidates") or [] if isinstance(c, dict)][:int(dcfg(cfg)["candidates"])]
    added = add_suggestions(root, day, cands, stories)
    best_i = out.get("best", -1)
    best = None
    if isinstance(best_i, int) and 0 <= best_i < len(cands) and (cands[best_i].get("strength") or 0) >= 4:
        days = int(dcfg(cfg)["hook_days"])
        fresh = [c for c in cands if (c.get("strength") or 0) >= 4 and not is_evergreen({**c, "source_day": day}, day, days)]
        if dcfg(cfg)["prefer_fresh_hook"] and is_evergreen({**cands[best_i], "source_day": day}, day, days) and fresh:
            log(f"Deep dive: best pick has no hook this week; {fresh[0].get('topic', '')} has one")   # 12-15, item 13
            best_i = cands.index(fresh[0])
        if news_heavy(root, cfg, day) and str(cands[best_i].get("kind") or "") in NEWS_KINDS:
            alt = [c for c in cands if (c.get("strength") or 0) >= 4 and str(c.get("kind") or "") in EXPLAIN_KINDS]
            if alt:                              # 12-19: the dive had become a second take on the briefing's news
                log(f"Deep dive: {news_count(root, day)} news reactions this week; explainer {alt[0].get('topic', '')} instead")
                best_i = cands.index(alt[0])
        bt = cands[best_i].get("topic", "")
        best = next((x for x in load_queue(root) if x["topic"] == bt and x["status"] == "suggested"), None)
    log(f"Deep dive suggestions: {len(added)} new" + (f"; best today: {best['topic']}" if best else "; none strong enough today"))
    return {"added": added, "best": best, "stories": stories}


# ---------- the mix (Steven, 12-19: "get the deep dive going with good quality"): explainers first ----------
# From 12-15 the hook rule turned the dive into a second take on the briefing's news (4 of 4 topics, each a recent
# Must read); through 12-14 about 70% explained a mechanism, a number or a concept the briefing can't.
EXPLAIN_KINDS = ("technical", "concept", "trajectory", "breakthrough")
NEWS_KINDS = ("developing", "controversy")


def news_count(root: Path, day: str, days: int = 7) -> int:
    """Deep dives written in the DAYS before DAY whose topic reacted to news (kind developing or controversy)."""
    return sum(1 for r in recent(root, day, days)
               if str((r.get("pick") or {}).get("kind") or "") in NEWS_KINDS and r.get("status") in ("written", "published"))


def news_heavy(root: Path, cfg: dict, day: str) -> bool:
    return news_count(root, day) >= int(dcfg(cfg).get("news_per_week", 2))


def ensure_next(root: Path, log=print, cfg: dict | None = None, day: str = "") -> dict | None:
    """Keep Up next non-empty (Steven, 2026-10-19: "the queue should never be empty"): if nothing is queued, the
    strongest recent suggestion goes to the top (4+ first, else the best rated 3; a 2 is too thin to air), so the next deep dive is always
    known in advance and can be changed on the dashboard or from the note."""
    top_up_explainers(root, log, cfg)
    if queued(root):
        return queued(root)[0]
    cands = [x for x in load_queue(root) if x["status"] == "suggested" and (x.get("strength") or 0) >= 4] \
        or [x for x in load_queue(root) if x["status"] == "suggested" and (x.get("strength") or 0) >= 3]
    if not cands:
        return None
    heavy = bool(cfg) and news_heavy(root, cfg, day or dt.date.today().isoformat())
    best = sorted(cands, key=lambda x: (x.get("strength") or 0, heavy and str(x.get("kind") or "") in EXPLAIN_KINDS,
                                        x.get("source_day", ""), x.get("created", "")), reverse=True)[0]
    it = set_status(root, best["id"], "queued", auto=True)
    log(f"Deep dive up next: {it['topic']} (Claude's pick; change it on the dashboard)")
    return it


def top_up_explainers(root: Path, log=print, cfg: dict | None = None) -> list:
    """Keep deepdive.explainers_ahead explainers in Up next, always (Steven, 12-20: "yes and do this always"): the
    newest strong (4+) explainer suggestions join the end of the queue. -> the topics added."""
    want = int(dcfg(cfg or {})["explainers_ahead"])
    have = sum(1 for x in queued(root) if str(x.get("kind") or "") in EXPLAIN_KINDS)
    pool = sorted([x for x in load_queue(root) if x["status"] == "suggested" and (x.get("strength") or 0) >= 4
                   and str(x.get("kind") or "") in EXPLAIN_KINDS],
                  key=lambda x: (x.get("source_day", ""), x.get("created", "")), reverse=True)
    added = []
    for x in pool[:max(0, want - have)]:
        set_status(root, x["id"], "queued", auto=True)
        added.append(x["topic"])
    if added:
        log(f"Deep dive up next: {len(added)} explainer(s) added to keep {want} ahead: " + "; ".join(a[:50] for a in added))
    return added


def requeue_stranded(root: Path, before: str, log=print) -> list:
    """Topics marked scheduled for a day that came and went with no deep dive written go back to the TOP of Up next,
    oldest first (11-22 → 11-30: nine topics sat as "scheduled" for past days, invisible to the queue). -> topics."""
    days = {r.get("day") for r in records(root) if r.get("status") in ("written", "published")}
    items = load_queue(root)
    lost = sorted([x for x in items if x["status"] == "scheduled" and (x.get("for_day") or "") < before
                   and x.get("for_day") not in days], key=lambda x: x.get("for_day", ""))
    if not lost:
        return []
    rest = sorted([x for x in items if x["status"] == "queued"], key=lambda x: x.get("order", 0))
    for n, x in enumerate(lost + rest, 1):
        x["status"], x["order"] = "queued", n
        x["status_at"] = dt.datetime.now().isoformat(timespec="seconds")
    save_queue(root, items)
    log(f"Deep dive: {len(lost)} topic(s) scheduled for a day that had none, back at the top of Up next: "
        + "; ".join(x["topic"][:50] for x in lost))
    return [x["topic"] for x in lost]


def plan_today(root: Path, cfg: dict, day: str, llm=None, log=print) -> dict | None:
    """Refresh suggestions, then choose today's deep dive: Steven's queue first, else today's best suggestion
    (within the weekly cap). The choice is marked 'scheduled' for DAY -> the queue item, or None."""
    already = scheduled_for(root, day)
    if already:
        return already
    try:
        res = suggest(root, cfg, day, llm, log)
    except Exception as e:  # noqa: BLE001
        log(f"Deep dive suggestions failed: {e}")
        res = {"best": None}
    if _week_count(root, day) >= int(dcfg(cfg)["max_per_week"]):
        log(f"Deep dive: weekly cap ({dcfg(cfg)['max_per_week']}) reached; suggestions kept for later")
        ensure_next(root, log, cfg, day)
        return None
    pick = (queued(root) or [None])[0] or res.get("best") or ensure_next(root, log, cfg, day)   # the top of Up next airs
    if not pick:
        return None
    it = set_status(root, pick["id"], "scheduled", for_day=day)
    log(f"Deep dive today: {it['topic']} ({'from Up next' if pick.get('order') else 'best suggestion'})")
    ensure_next(root, log, cfg, day)                          # tomorrow's is known now
    return it


def plan_ahead(root: Path, cfg: dict, target: str, llm=None, log=print) -> dict | None:
    """Choose TARGET day's deep dive now (the afternoon before): Steven's queue first, else the best of today's
    suggestions. -> the queue item, marked scheduled for TARGET, or None."""
    already = scheduled_for(root, target)
    if already:
        return already
    requeue_stranded(root, target, log)
    today = dt.date.today().isoformat()
    try:
        res = suggest(root, cfg, today, llm, log)
    except Exception as e:  # noqa: BLE001
        log(f"Deep dive suggestions failed: {e}")
        res = {"best": None}
    if _week_count(root, target) >= int(dcfg(cfg)["max_per_week"]):
        log(f"Deep dive: weekly cap ({dcfg(cfg)['max_per_week']}) reached; no draft for {target}")
        return None
    pick = (queued(root) or [None])[0] or res.get("best") or ensure_next(root, log, cfg, target)
    if not pick:
        return None
    it = set_status(root, pick["id"], "scheduled", for_day=target)
    log(f"Deep dive for {target}: {it['topic']} ({'from Up next' if pick.get('order') else 'best suggestion'})")
    ensure_next(root, log, cfg, target)
    return it


def draft_tomorrow(root: Path, cfg: dict, log=print) -> dict:
    """The afternoon draft (Steven, 2026-10-29): write and check tomorrow's deep dive now, save it to Drive with
    empty "Steven's take" and "Notes for the editor" sections, and nudge the phone. Voiced in the morning."""
    target = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    if (latest(root, target) or {}).get("status") in ("written", "published"):   # a failed one may be redrafted (12-16)
        return {"skipped": f"{target} already has a deep dive record"}
    item = plan_ahead(root, cfg, target, log=log)
    if not item:
        return {"skipped": "nothing to draft"}
    apply_brief_reply(root, cfg, target, item, log)     # a "B:" brief sent by email before the draft (12-13)
    rec = run_or_next(root, cfg, target, log=log, tts=False, draft=True)
    if rec.get("status") != "written":
        return {"skipped": rec.get("reason") or rec.get("status")}
    out = {"day": target, "title": rec.get("title"), "status": "drafted"}
    try:
        from . import drivedocs
        out["doc"] = drivedocs.save_deepdive_draft(root, cfg, target, log=log)
    except Exception as e:  # noqa: BLE001
        log(f"draft doc not saved: {e}"[:200])
    try:
        from . import ntfy
        ntfy.notify(cfg, "AI Briefing · tomorrow's deep dive", f"{rec.get('title')}: the draft is in your email and in "
                    "Drive. Reply with your take (D) and notes (N), use the one-page form, or talk it through in the Doc.",
                    click=out.get("doc", ""),
                    tags=("notebook",), root=root)
    except Exception:  # noqa: BLE001
        pass
    try:                                         # the draft itself in the email, with the take/notes slots (11-20),
        from . import editor_note, mailer, takes     # and the editor's note folded in (12-15)
        if mailer.ecfg(cfg).get("test_to"):
            review = takes.upload_dd_review(root, cfg, target, rec.get("title", ""))
            r = editor_note.send_draft(root, cfg, target, rec.get("title", ""), doc=out.get("doc", ""),
                                       review=review, log=log)
            out["email"], out["note"] = r.get("ok", False), r.get("ok", False) and r.get("note", False)
        else:
            log("draft email not sent: email.test_to is not set")
    except Exception as e:  # noqa: BLE001
        log(f"draft email not sent: {e}"[:200])
    return out


def apply_brief_reply(root: Path, cfg: dict, target: str, item: dict, log=print) -> str:
    """Before the afternoon draft: the latest "B: <brief>" Steven sent about TARGET's deep dive (a reply to the evening
    note or to the draft email, or the one-page form) becomes the brief of ITEM, the topic just scheduled for TARGET.
    -> the brief applied, or ''."""
    try:
        from . import takes
        brief = takes.fetch_dd_brief(root, cfg, target, log)
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: brief by email not read ({e})"[:200])
        return ""
    if not brief or brief == brief_of(item):
        return ""
    try:
        set_brief(root, item["id"], brief)
    except (KeyError, ValueError):
        return ""
    log(f"Deep dive {target}: your brief for the editor from email ({len(brief.split())} words) is on {item['topic'][:60]}")
    return brief


def _put_take_part(root: Path, day: str, text: str, cfg: dict, log=print) -> bool:
    """Steven's take into DAY's written parts (not yet voiced). -> changed?"""
    from . import takes
    from .audio import script_markdown
    p = root / DIR / f"{day}.parts.json"
    if not p.is_file():
        return False
    data = json.loads(p.read_text("utf-8"))
    parts = [tuple(x) for x in data["parts"]]
    text = takes.tidy(text)[:TAKE_MAX]
    if takes.problems(text, cfg):
        log("Deep dive: the take from the draft Doc was held back (privacy check)")
        return False
    part = ("steven_take", f"Here's {takes.LABEL}. {text}")
    if any(n == "steven_take" for n, _ in parts):
        new = [part if n == "steven_take" else (n, t) for n, t in parts]
    else:
        i = next((k for k, (n, _) in enumerate(parts) if n == "Outro"), len(parts))
        new = parts[:i] + [part] + parts[i:]
    if new == parts:
        return False
    data["parts"] = new
    p.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (root / DIR / f"{day}.script.md").write_text(script_markdown(f"Deep dive: {data['title']}", new, {"take": "from the draft Doc"}), "utf-8")
    return True


def apply_draft_feedback(root: Path, cfg: dict, day: str, log=print) -> dict:
    """The morning after a draft: read the Doc back (take, notes). A take goes in; notes mean the writer revises the
    draft (checked again) with the take kept. -> {"take": bool, "revised": bool}."""
    from . import drivedocs
    rec = latest(root, day) or {}
    if rec.get("status") != "written" or not rec.get("draft"):
        return {}
    fb = drivedocs.fetch_deepdive_draft(root, cfg, day, log)
    try:                                         # the email thread and the one-page form too (11-20): latest wins
        from . import takes
        more = takes.fetch_dd_feedback(root, cfg, day, log)
        if more.get("take"):
            fb["take"] = more["take"]
        if more.get("notes"):
            fb["notes"] = (fb.get("notes", "") + " " + more["notes"]).strip()
        if more.get("brief"):
            fb["brief"] = more["brief"]
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: email/form feedback not read ({e})"[:200])
    out = {"take": False, "revised": False}
    qid = (rec.get("pick") or {}).get("queue_id")
    brief = fb.get("brief", "")
    if brief and brief != str((rec.get("pick") or {}).get("angle") or "").strip():
        # a brief sent after the draft was written (12-13): the revision follows it, and it becomes the topic's brief
        fb["notes"] = (f"Brief for the editor (revise the draft to follow it): {brief} " + fb.get("notes", "")).strip()
    if fb.get("take") and qid:
        with contextlib.suppress(KeyError):
            set_take(root, qid, fb["take"])
        out["take"] = True
    notes = fb.get("notes", "")
    if notes and qid:
        previous = written_md(root, day, cfg)
        items = load_queue(root)
        for x in items:
            if x["id"] == qid:
                x.update(status="scheduled", for_day=day)
        save_queue(root, items)
        if brief:
            with contextlib.suppress(KeyError, ValueError):
                set_brief(root, qid, brief)
        log(f"Deep dive {day}: revising the draft from your notes ({len(notes.split())} words)")
        r = run(root, cfg, day, log=log, tts=False, notes=notes, previous=previous)
        out["revised"] = r.get("status") == "written"
        if not out["revised"]:                       # the revision failed its checks: keep the draft, say so
            log(f"Deep dive {day}: revision not used ({r.get('reason')}); the draft stands")
            rec2 = {**rec, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "written", "revision_failed": r.get("reason", "")}
            append_jsonl(root / LOG, [rec2])
            with contextlib.suppress(KeyError):
                set_status(root, qid, "done", done_day=day, title=rec.get("title", ""))
            if fb.get("take"):
                _put_take_part(root, day, fb["take"], cfg, log)
    elif fb.get("take"):
        _put_take_part(root, day, fb["take"], cfg, log)
    return out


# ---------- run ----------

def _week_count(root: Path, day: str) -> int:
    """Deep-dive DAYS in the last week (a re-recording or a write+voice pair is one day, not two)."""
    return len({r.get("day") for r in recent(root, day, 6)})


def host_names(cfg: dict) -> tuple:
    """First names the two voices use for each other ("..., Bella."): their lines are talk, not claims (12-19)."""
    i = icfg(cfg)
    names = [str(i.get(k) or "") for k in ("host_name", "sceptic_name")] + [str(x) for x in (i.get("names") or [])]
    names += [str(v) for v in (dcfg(cfg).get("host_names") or [])] + ["Bella", "Michael", "Emma", "George"]
    return tuple(dict.fromkeys(n.split()[0] for n in names if n.strip()))


# Failures of the line or the subscription, not of the topic (12-16: "Can't reach the API server (ENOTFOUND)" at
# 15:30 lost the 12-17 dive). They keep the topic, skip the second topic (it would fail the same way) and leave the
# advance draft to one retry at the evening check (retry_advance).
TRANSIENT = {"network": ("enotfound", "can't reach", "cannot reach", "connecterror", "connection refused",
                         "connection reset", "nodename nor servname", "gaierror", "name resolution", "eai_again",
                         "network is unreachable", "no route to host", "temporary failure"),
             "usage": ("usage limit", "limit reached", "hit your limit", "rate limit", "rate_limit", "overloaded"),
             "timeout": ("timed out", "timeout", "timeoutexpired")}


def transient(err) -> str:
    """'network', 'usage' or 'timeout' when ERR (an exception or its text) is the line or the subscription failing,
    not the topic; '' otherwise."""
    t = f"{type(err).__name__}: {err}".lower() if isinstance(err, BaseException) else str(err or "").lower()
    return next((k for k, words in TRANSIENT.items() if any(w in t for w in words)), "")


def _failed_rec(root: Path, day: str, e: Exception, item: dict | None, kw: dict) -> dict:
    """The record of a dive that raised: in the log, so the dashboard, the morning and the evening retry see why."""
    rec = {"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "failed",
           "reason": f"{type(e).__name__}: {e}"[:200], "transient": transient(e)}
    if item:
        rec["pick"] = {"topic": item.get("topic", ""), "kind": item.get("kind"), "queue_id": item.get("id")}
    if kw.get("draft"):
        rec["advance"] = True                    # the afternoon draft (never "draft": that means a draft was written)
    append_jsonl(root / LOG, [rec])
    return rec


def fallback_topic(root: Path, cfg: dict, day: str, log=print) -> dict | None:
    """The topic tried when the day's first one fails: the top banked explainer in Up next (explainers_ahead keeps
    three waiting; they need no news hook, so they hold up best on a bad day), else the top of Up next."""
    top_up_explainers(root, log, cfg)
    return next((x for x in queued(root) if str(x.get("kind") or "") in EXPLAIN_KINDS), None) \
        or ensure_next(root, log, cfg, day)


def run_or_next(root: Path, cfg: dict, day: str, log=print, **kw) -> dict:
    """run(), and when it fails (no live sources, a failed check) the top banked explainer in Up next once, so a day
    is not lost to one bad topic (12-17: one topic, no sources, no deep dive). The failed topic stays marked failed
    with its reason; Steven sees both in the log and the draft email. A transient failure (the network, the usage
    limit, a timeout: 12-16) keeps the topic scheduled for DAY and tries nothing else: the evening retry or the
    morning run writes it once the line is back."""
    try:
        rec = run(root, cfg, day, log=log, **kw)
    except Exception as e:  # noqa: BLE001 - the writer or the network: try the next topic, then give up
        log(f"Deep dive: first topic failed ({type(e).__name__}: {e})"[:240])
        item = scheduled_for(root, day)
        kind = transient(e)
        if item and not kind:
            set_status(root, item["id"], "failed", note=f"{type(e).__name__}: {e}"[:200])
        rec = _failed_rec(root, day, e, item, kw)
        if kind:
            log(f"Deep dive: {kind} failure, not the topic's: it stays scheduled for {day}"
                + (f" ({item['topic'][:60]})" if item else "") + "; no second topic now")
            return rec
    if rec.get("status") != "failed" or not dcfg(cfg).get("fallback", True) or kw.get("topic"):
        return rec
    nxt = fallback_topic(root, cfg, day, log)
    if not nxt:
        log("Deep dive: no second topic in Up next")
        return rec
    set_status(root, nxt["id"], "scheduled", for_day=day)
    log(f"Deep dive: trying the next topic instead: {nxt['topic']}")
    try:
        rec2 = run(root, cfg, day, log=log, **kw)
    except Exception as e:  # noqa: BLE001
        log(f"Deep dive: second topic failed too ({type(e).__name__}: {e})"[:240])
        set_status(root, nxt["id"], "queued")
        _failed_rec(root, day, e, nxt, kw)
        return rec
    rec2["fallback_from"] = rec.get("reason", "")
    return rec2


def retry_advance(root: Path, cfg: dict, log=print) -> dict:
    """The evening check (schedule.preflight, 21:00 / 23:00) redrafts tomorrow's dive when the 15:30 draft failed on
    the line or the subscription (12-16), deepdive.advance_retries times (default once). Nothing when tomorrow is
    drafted already, when the failure was the topic's (the morning run writes a fresh one), or when the retries are
    used up. -> draft_tomorrow's result, or {"skipped": why}."""
    target = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    recs = [r for r in records(root) if r.get("day") == target]
    if not recs:
        return {"skipped": f"no advance run for {target}"}
    last = recs[-1]
    if last.get("status") != "failed":
        return {"skipped": f"{target} is {last.get('status')}"}
    if not last.get("transient"):
        return {"skipped": f"the draft failed on its topic ({str(last.get('reason', ''))[:80]}); the morning writes one"}
    tries = sum(1 for r in recs if r.get("status") == "failed" and r.get("transient") and r.get("advance"))
    allowed = int(dcfg(cfg).get("advance_retries", 1))
    if tries > allowed:
        return {"skipped": f"retried {tries - 1} time(s) already; the morning run writes it"}
    log(f"Deep dive: the {target} draft failed at {str(last.get('at', ''))[11:16]} ({last.get('transient')}: "
        f"{str(last.get('reason', ''))[:100]}); trying again now")
    return draft_tomorrow(root, cfg, log)


def run(root: Path, cfg: dict, day: str, log=print, topic: str = "", force: bool = False,
        llm_pick=None, llm_write=None, tts=True, draft: bool = False, notes: str = "", previous: str = "",
        llm_check=None, judge=None, finder=None, qid: str = "", llm_guest=None, guest_client=None) -> dict:
    """Write (and voice) DAY's deep dive: the scheduled queue item, or plan one now. draft: written the day before
    for Steven's review (recorded as such). notes/previous: Steven's "Notes for the editor" and the draft they are
    about: the writer revises the draft following the notes (v0.2.31)."""
    from . import stages
    from .dive import check_links
    from .record import page_text
    c = dcfg(cfg)
    rec = {"day": day, "at": dt.datetime.now().isoformat(timespec="seconds")}
    if topic:
        item = add_manual(root, topic, day=day)
        if not item:                             # the topic is already in the queue (e.g. the dive being rebuilt): reuse it
            item = next((q for q in load_queue(root) if _similar(q.get("topic", ""), topic)), None)
        item = set_status(root, item["id"], "scheduled", for_day=day) if item else None
    elif qid:                                    # a named queue item (special editions)
        item = next((q for q in load_queue(root) if q.get("id") == qid), None)
    else:
        item = scheduled_for(root, day)
        if not item:
            if not force and _week_count(root, day) >= int(c["max_per_week"]):
                rec.update(status="skipped", reason=f"weekly cap ({c['max_per_week']}) reached")
                append_jsonl(root / LOG, [rec])
                log(f"Deep dive: skipped, {rec['reason']}")
                return rec
            item = plan_today(root, cfg, day, llm_pick, log)
    if not item:
        rec.update(status="skipped", reason="nothing in the queue and no suggestion strong enough today")
        append_jsonl(root / LOG, [rec])
        log(f"Deep dive: none today ({rec['reason']})")
        return rec
    persp = (root / cfg["paths"]["perspective"]).read_text("utf-8")
    system, _ = stages.web_system_prompt(persp)          # the writer has web access: no private context
    pick = {"topic": item["topic"], "kind": item.get("kind"), "why_today": item.get("why_today", ""),
            "angle": item.get("angle", ""), "search_hints": item.get("search_hints") or []}
    why_line, evergreen = why_today_for(item, day, int(c["hook_days"]))     # a hook within 7 days, else labelled
    rec["pick"] = {**pick, "queue_id": item["id"], "origin": item.get("origin"), "evergreen": evergreen,
                   "hook_date": item.get("hook_date", "")}
    log(f"Deep dive: {pick['topic']} ({pick.get('kind')}): {pick.get('why_today', '')}")
    chosen = []
    src_stories = {}
    d0 = dt.date.fromisoformat(item.get("source_day") or day)
    for back in range(0, 30):                       # a queued topic can draw on stories from several days
        for s in _stories(root, (d0 - dt.timedelta(days=back)).isoformat()):
            for i in s.get("ids", []):
                src_stories.setdefault(i, s)
    for i in item.get("story_ids") or []:
        s = src_stories.get(i)
        if s and s not in chosen:
            chosen.append(s)
    if not chosen:
        chosen = [s for s in _stories(root, day) if s.get("section") == "must"][:2]
    if not chosen:                                   # a draft for tomorrow: today's stories are the latest there are
        for back in range(1, 4):
            chosen = [s for s in _stories(root, (dt.date.fromisoformat(day) - dt.timedelta(days=back)).isoformat())
                      if s.get("section") == "must"][:2]
            if chosen:
                break

    # 2 write
    mat, corpus = material(root, chosen)
    from .audio import voice_wpm
    wpm = voice_wpm(((cfg.get("audio") or {}).get("deepdive_voice")) or "af_bella", root)
    words = int(float(c["minutes"]) * wpm * 0.95)
    max_words = int(float(c.get("max_minutes", 13)) * wpm)       # a touch longer when the topic needs the detail
    # a manual topic on a flagship day is a one-off unless it rebuilds that day's flagship (2026-10-31: the Saturday
    # rebuild came out in one voice)
    flag = EDITION != "special" and is_flagship(cfg, day) and (not topic or any(r.get("day") == day and r.get("format") == "flagship"
                                                       for r in records(root)))
    fc = fcfg(cfg)
    if flag:                                     # Saturday: the weekly two-voice flagship (Steven, 2026-10-27)
        words, max_words = int(float(fc["minutes"]) * wpm * 0.95), int(float(fc["max_minutes"]) * wpm)
        chosen_week = [s for back in range(0, 7) for s in _stories(root, (dt.date.fromisoformat(day)
                                                                           - dt.timedelta(days=back)).isoformat())
                       if s.get("section") == "must" and s not in chosen][:6]
        mat, corpus = material(root, chosen + chosen_week, chars=12000)
    wt, wv = stages.prompt("deepdive_flagship" if flag else "deepdive_write")
    hints = "; ".join(pick.get("search_hints") or [])
    if notes:                                        # Steven's notes on the draft: the one instruction the writer must follow
        mat = (f"EDITOR'S NOTES FROM STEVEN (follow these; they override the angle where they differ): {notes}\n\n"
               f"THE DRAFT THEY REFER TO (revise it: keep what the notes don't touch):\n{previous[:12000]}\n\n" + (mat or ""))
    share = lambda f: str(int(words * f))
    user = (wt.replace("{{words}}", str(words)).replace("{{max_words}}", str(max_words))
              .replace("{{w_why}}", share(0.11)).replace("{{w_plain}}", share(0.25)).replace("{{w_evidence}}", share(0.25))
              .replace("{{w_readings}}", share(0.17)).replace("{{w_sowhat}}", share(0.14)).replace("{{w_watch}}", share(0.08))
              .replace("{{topic}}", pick["topic"]).replace("{{why_today}}", why_line)
              .replace("{{angle}}", angle_for(pick) + (f" Look up: {hints}." if hints else ""))
              .replace("{{minutes}}", str(fc["minutes"])).replace("{{host}}", fc["host_name"])
              .replace("{{sceptic}}", fc["sceptic_name"])
              .replace("{{interjections}}", "" if flag or EDITION == "special" else interjection_text(cfg))
              .replace("{{material}}", mat or "(no archived text)"))
    llm_write = llm_write or _backend(cfg, bool(c["web"]))
    out = stages._ask(llm_write, system, user, 9000)
    if not _has_sources(out):                    # 12-22: two of four rehearsals got a 19k-character answer with no
        _keep_raw(root, day, out)                # sources and 530 usable words; the next run was fine. Keep it, ask again.
        log("Deep dive: the answer carried no sources; asking once more")
        out = stages._ask(llm_write, system, user, 9000)
        rec["write_retried"] = True
    by_id = {s.get("id"): str(s.get("text", "")) for s in out.get("sections") or [] if isinstance(s, dict)}
    sections = [(sid, by_id[sid]) for sid in SECTIONS if by_id.get(sid)]
    if flag:                                     # turns, in section order: ("evidence~sceptic", text)
        turns = [t for t in out.get("turns") or [] if isinstance(t, dict) and t.get("section") in SECTIONS
                 and t.get("speaker") in ("host", "sceptic") and str(t.get("text", "")).strip()]
        turns.sort(key=lambda t: SECTIONS.index(t["section"]))          # stable: keeps the order within a section
        sections = [(f"{t['section']}~{t['speaker']}", str(t["text"])) for t in turns]
    elif EDITION != "special" and interjection_text(cfg):        # daily dive with the sceptic's interjections (12-10)
        sections = with_turns(sections, out.get("turns") or [], [x for x in icfg(cfg)["sections"] if x in SECTIONS])

    why_sents = " ".join(t for s_, t in sections if base_section(s_) == "why_today")
    if why_sents and not evergreen and stale_opening(why_sents, day, int(c["hook_days"])):
        rec["stale_opening"] = stale_opening(why_sents, day, int(c["hook_days"]))
        log(f"Deep dive: why today opens on an old date ({rec['stale_opening']})")

    # 3 check
    srcs = [dict(s) for s in out.get("sources") or [] if isinstance(s, dict) and str(s.get("url", "")).startswith("http")][:MAX_SOURCES]
    live = check_links([s["url"] for s in srcs], cfg)
    srcs_live = [s for s in srcs if live.get(s["url"])]
    for s in srcs_live:
        if live.get(s["url"]) == "paywalled":              # kept and labelled; its text is not read (11-09)
            s["paywalled"] = True
    rec["sources_dropped"] = [s["url"] for s in srcs if not live.get(s["url"])]
    rec["sources_paywalled"] = [s["url"] for s in srcs_live if s.get("paywalled")]
    n_open = sum(1 for s in srcs_live if not s.get("paywalled"))
    for s in [s for s in srcs_live if not s.get("paywalled")][:MAX_SOURCES]:   # 12-20: every open source (was 8: the
        t = source_text(s["url"], cfg, SOURCE_CHARS, page_text)         # quote checked as "not found" was in the 11th)
        if t:
            corpus.append(t)
    if len(srcs_live) < 2 or n_open < 1:
        rec.update(status="failed", reason=f"only {len(srcs_live)} live source(s), {n_open} open", title=out.get("title", ""))
        set_status(root, item["id"], "failed", note=rec["reason"])
        append_jsonl(root / LOG, [rec])
        log(f"Deep dive: not published, {rec['reason']}")
        return rec
    sections, notes, fatal = check_script(sections, corpus, cfg)
    rec["checks"] = notes
    if not fatal and (llm_check is not None or c.get("fact_check")):     # sentence check before recording (v0.2.33)
        sections, srcs_live, fnotes = _fact_check(root, cfg, day, sections, corpus, srcs_live, system,
                                                  llm_check, judge, finder, log)
        notes += fnotes
        rec["checks"] = notes
    if fatal or len({base_section(s) for s, _ in sections}) < 4:
        rec.update(status="failed", reason="script failed checks: " + "; ".join(notes[-2:]), title=out.get("title", ""))
        set_status(root, item["id"], "failed", note=rec["reason"])
        append_jsonl(root / LOG, [rec])
        log(f"Deep dive: not published, {rec['reason']}")
        return rec
    seg = None                                   # a modelled guest (staging only: modelguest.gate; Steven, 12-24)
    if not flag and EDITION != "special":
        try:
            from . import modelguest
            seg = modelguest.for_dive(root, cfg, day, pick["topic"], pick.get("angle", ""), llm=llm_guest,
                                      client=guest_client, log=log)
        except Exception as e:  # noqa: BLE001 - a segment never stops the dive
            log(f"Deep dive: modelled guest skipped ({type(e).__name__}: {e})")
            seg = None
    seg_words = sum(len(t.split()) for _, t in seg["parts"]) if seg else 0
    cap = max_words - seg_words
    while sum(len(t.split()) for _, t in sections) > cap and len({base_section(s) for s, _ in sections}) > 4:
        drop = "readings" if any(base_section(s) == "readings" for s, _ in sections) else base_section(sections[-2][0])
        sections = [(s, t) for s, t in sections if base_section(s) != drop]
        notes.append(f"over {cap} words: left out {drop}")
    budget = int((fc.get("max_spoken_words") if flag else c.get("max_spoken_words")) or 0)   # ~10 min (critic 12-19 #4)
    if budget and EDITION != "special":          # a special edition keeps its own length
        t0 = re.sub(r"\s+", " ", str(out.get("title") or pick["topic"])).strip()[:90]
        fixed = len(dive_opener(day, t0, cfg, flag, sections).split()) + len(outro().split()) + seg_words
        sections, tnote = budget_trim(sections, budget, fixed, log)
        if tnote:
            notes.append(tnote)
            rec["trimmed"] = tnote.split(",")[0]

    # 3b the lines readers see first (email, site) come from the CHECKED body, never from the suggestion text
    from .consistency import check_header
    body = " ".join(t for _, t in sections)
    why_sec = " ".join(t for s, t in sections if base_section(s) == "why_today" and not s.endswith("~sceptic"))
    hay_all = " ".join(corpus)
    why_line, wn = check_header(" ".join(re.split(r"(?<=[.!?])\s+", why_sec)[:2]), body, hay_all)
    summary, sn = check_header(str(out.get("summary", "")).strip(), body, hay_all)
    if not summary:                              # nothing in the model's summary survived: use the checked opening
        summary = why_line or " ".join(re.split(r"(?<=[.!?])\s+", body)[:2])
    notes += wn + sn
    rec["checks"] = notes

    # 4 publish files
    title = re.sub(r"\s+", " ", str(out.get("title") or pick["topic"])).strip()[:90]
    d = root / DIR
    d.mkdir(parents=True, exist_ok=True)
    tk = take_part(item, cfg, log)               # Steven's take, set from the preview email, queue page or dashboard
    if not tk and force:                         # a rebuild of the day's dive keeps the take Steven already gave it
        try:
            old = json.loads((root / DIR / f"{day}.parts.json").read_text("utf-8"))
            tk = next((tuple(x) for x in old["parts"] if x[0] == "steven_take"), None)
        except (OSError, ValueError, KeyError):
            tk = None
    if tk:
        rec["take"] = True
    first = dive_opener(day, title, cfg, flag, sections)
    if not flag and any(n.endswith("~sceptic") for n, _ in sections):   # the listener is told who breaks in
        rec["interjections"] = sum(1 for n, _ in sections if n.endswith("~sceptic"))
    body = sections
    if seg:
        from .modelguest import place
        body = place(sections, seg["parts"])
        rec["modelguest"] = {"person": seg["person"], "fan": seg["fan"], "fan_voice": seg["fan_voice"],
                             "url": seg["source"]["url"], "channel": seg["source"]["channel"],
                             "published": str(seg["source"]["published"])[:10], "words": seg_words,
                             "trial": seg.get("trial", False), "staging": True}
    parts = [("Opener", first)] + body + ([tk] if tk else []) + [("Outro", outro())]
    from .scriptcraft import split_parts
    parts = split_parts(parts)                   # ~90-word spoken paragraphs, beats first (critic 12-12 #7)
    if flag:
        rec["format"] = "flagship"
    from .profiles import profile
    from .editorial import _KIND_WORD
    src_md = "\n".join(f"- [{s.get('title') or s['url']}]({s['url']}) · {_KIND_WORD.get(profile({'url': s['url']})['kind'], 'source')}"
                       + (" (paywalled)" if s.get("paywalled") else "")
                       + (f": {s['what']}" if s.get("what") else "") for s in srcs_live)
    from .links import scrub_output
    notes_md, _ = scrub_output(
        f"# Deep dive: {title}\n\n*AI Briefing · {day} · "
        + ("the weekly flagship, two voices · " if flag else "")
        + ("special edition" if EDITION == "special" else "follows today's briefing") + " · written and read by AI from public sources*\n\n"
        f"{summary}\n\n" + (f"*Suggested by {item.get('suggested_by')}.*\n\n" if item.get("suggested_by") else "")
        + (f"**Why today.** {why_line}\n\n" if why_line else "") + f"## Sources\n\n{src_md}\n"
        + (f"\n## Modelled guest\n\n- [{seg['source']['title']}]({seg['source']['url']}) · {seg['source']['channel']}, "
           f"{str(seg['source']['published'])[:10]}: summarised by {seg['fan']}, a fictional fan of {seg['person']}"
           + (" (TRIAL: " + seg["eligibility"] + ")" if seg.get("trial") else "") + "\n" if seg else ""), cfg)
    (d / f"{day}.md").write_text(notes_md, "utf-8")
    from .audio import script_markdown
    if seg:                                      # the segment's attribution and checks, for review (staging)
        from .modelguest import script_md
        (d / f"{day}.modelguest.md").write_text(script_md(seg), "utf-8")
    stamp = f" [TRIAL: modelled guest, {seg['eligibility']}]" if seg and seg.get("trial") else ""
    (d / f"{day}.script.md").write_text(script_markdown(f"Deep dive: {title}{stamp}", parts, {"script_model": getattr(llm_write, "label", ""),
                                                                                         "prompt": wv}), "utf-8")
    rec.update(status="written", title=title, kind=pick.get("kind"), sources=[s["url"] for s in srcs_live],
               words=sum(len(t.split()) for _, t in parts), file=f"{DIR}/{day}.md", prompt_write=wv)
    if draft:
        rec["draft"] = True
    if notes:
        rec["revised_from_notes"] = True
    (d / f"{day}.parts.json").write_text(json.dumps({"title": title, "parts": parts, **(
        {"fan_voice": seg["fan_voice"]} if seg else {})}, ensure_ascii=False), "utf-8")
    if tts:
        rec["minutes"] = _render(root, cfg, day, title, parts, seg["fan_voice"] if seg else None)
        rec["voice"] = c.get("voice") or (cfg.get("audio") or {}).get("deepdive_voice") or "af_bella"
        rec["status"] = "published"
    set_status(root, item["id"], "done", done_day=day, title=title)
    append_jsonl(root / LOG, [rec])
    log(f"Deep dive: {rec['status']} '{title}' · {rec['words']} words · {len(srcs_live)} live sources"
        + (f" · {rec.get('minutes')} min" if rec.get("minutes") else "") + (f" · checks: {'; '.join(notes)}" if notes else ""))
    return rec


def _render(root: Path, cfg: dict, day: str, title: str, parts: list, fan_voice: str | None = None) -> float:
    from . import audio
    from .episodes import rebuilt
    c = dcfg(cfg)
    d = root / DIR
    dsp = float((cfg.get("audio") or {}).get("deepdive_speed", 1.0))   # dives already run ~155 wpm (12-15)
    eng = audio.engine_from(cfg, c.get("voice") or (cfg.get("audio") or {}).get("deepdive_voice") or None, dsp)
    has_fan = any(n.endswith("~fan") for n, _ in parts)
    if any(n.endswith("~sceptic") for n, _ in parts) or has_fan:
        from .modelguest import FAN_VOICE
        sceptic = audio.engine_from(cfg, fcfg(cfg)["sceptic_voice"], dsp) if any(
            n.endswith("~sceptic") for n, _ in parts) else eng
        fan = audio.engine_from(cfg, fan_voice or FAN_VOICE, dsp) if has_fan else None
        eng = _TwoVoices(eng, sceptic, [n for n, _ in parts], fan)
    eng.check()
    from . import pronauto                       # words the voice would say wrong, fixed and verified before voicing
    said, _auto = pronauto.finalize(root, cfg, parts, day, log=print, label="deep dive")
    (d / f"{day}.spoken.txt").write_text("\n\n".join(f"[{n}]\n{t}" for n, t in said) + "\n", "utf-8")
    from . import sonic
    minutes = round(audio.render_mp3(eng, said, d / f"{day}.mp3", f"Deep dive: {title}",
                                     (cfg.get("audio") or {}).get("bitrate", "64k"), brand=sonic.for_audio(root)), 1)
    rebuilt(root, f"{EDITION}:{day}")
    return minutes


MAX_SOURCES = 20           # 12-20: a cap of 12 dropped sources the writer listed; held sentences cited them
SOURCE_CHARS = 120000      # 12-20: a 40k cut lost the CNAS report's cost estimate the dive cited


def source_text(url: str, cfg: dict, chars: int = SOURCE_CHARS, fetch=None) -> str:
    """The text the fact check reads for a source: an arXiv abstract page is read as the full paper (its HTML
    version, else the PDF), and a PDF as its text (12-20: the writer cited a paper's body; the check saw only the
    abstract and held the sentence)."""
    from .record import page_text
    fetch = fetch or page_text
    m = re.match(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/([\w.\-/]+?)(?:v\d+)?(?:\.pdf)?/?$", url)
    if m:
        t = fetch(f"https://arxiv.org/html/{m.group(1)}", cfg, chars)
        if len(t) > 3000:
            return t
        return pdf_text(f"https://arxiv.org/pdf/{m.group(1)}", cfg, chars) or fetch(url, cfg, chars)
    if url.lower().split("?")[0].endswith(".pdf"):
        return pdf_text(url, cfg, chars) or fetch(url, cfg, chars)
    return fetch(url, cfg, chars)


def pdf_text(url: str, cfg: dict, chars: int = SOURCE_CHARS) -> str:
    try:
        import io
        import pypdf
        from .netguard import client as guarded_client
        ua = (cfg.get("fetch") or {}).get("user_agent", "news-pipeline/0.1")
        with guarded_client(timeout=30, follow_redirects=True, headers={"User-Agent": ua}) as c:
            r = c.get(url)
        if r.status_code != 200 or not r.content.startswith(b"%PDF") or len(r.content) > 30_000_000:
            return ""
        out = []
        for pg in pypdf.PdfReader(io.BytesIO(r.content)).pages:
            out.append(pg.extract_text() or "")
            if sum(len(x) for x in out) >= chars:
                break
        return re.sub(r"[ \t]+", " ", "\n".join(out))[:chars]
    except Exception:  # noqa: BLE001 - no text, the page fetch is the fallback
        return ""


def latest(root: Path, day: str) -> dict | None:
    return next((r for r in reversed(records(root)) if r.get("day") == day), None)


def _fact_check(root: Path, cfg: dict, day: str, sections: list, corpus: list, srcs: list, system: str,
                llm_check=None, judge=None, finder=None, log=print) -> tuple:
    """audit.check_sections on the checked script: wrong sentences rewritten to the sources, a page found by search
    added to Sources (live, fetched now), then the script checks run again over the result. Never fails the dive.
    -> (sections, sources, notes)."""
    from . import audit
    from .audio import banned, spelled_figures
    try:
        if llm_check is None:
            from . import llm as _llm
            llm_check = _llm.for_stage(cfg, "critique")
            judge = judge or _llm.for_stage(cfg, "judge2")
            if finder is None and (cfg.get("factcheck") or {}).get("search", True):
                from . import factsearch, netguard
                ua = (cfg.get("fetch") or {}).get("user_agent", "news-pipeline/0.1")
                finder = factsearch.Finder(netguard.client(follow_redirects=True, timeout=12,
                                                           headers={"User-Agent": ua}), [], None)
        from . import semantic
        if semantic.scfg(cfg)["enabled"]:
            audit.SEMANTIC = semantic.Ranker(cfg)          # passages by meaning too (12-20); reset in finally
        new, res, pages = audit.check_sections(root, day, sections, corpus, llm_check, system, log=log, judge=judge,
                                               finder=finder, ok_sentence=lambda t: not (banned(t) or spelled_figures(t)),
                                               name=EDITION, hosts=host_names(cfg), cut_contradicted=True)
    except Exception as e:  # noqa: BLE001
        log(f"deep-dive fact check skipped: {type(e).__name__}: {e}"[:200])
        return sections, srcs, []
    finally:
        if audit.SEMANTIC is not None and audit.SEMANTIC.failed:
            log(f"deep-dive fact check: passages by meaning off ({audit.SEMANTIC.failed}); words only")
        audit.SEMANTIC = None
    have = {x["url"] for x in srcs}
    for pg in pages:
        if pg["url"] not in have:
            srcs = srcs + [{"url": pg["url"], "title": pg.get("title") or pg["outlet"],
                            "what": "found by the fact check" + (" (primary source)" if pg.get("primary") else "")}]
            corpus.append(pg["text"][:20000])
    new, again, _fatal = check_script(new, corpus, cfg)      # quotes, figures, privacy, audio rules once more
    notes = [f"fact check: {res['checked']} sentences, {len(res['fixes'])} rewritten, {len(pages)} source(s) added, "
             f"{len(res.get('cut') or [])} contradicted cut, {len(res['held'])} for Steven"] + again
    return new, srcs, notes


def voice(root: Path, cfg: dict, day: str, log=print) -> dict | None:
    """Record DAY's written deep dive (the script was written and checked before the briefing audio)."""
    rec = latest(root, day)
    if not rec or rec.get("status") != "written":
        return rec
    p = root / DIR / f"{day}.parts.json"
    data = json.loads(p.read_text("utf-8"))
    out = {**rec, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "published",
           "minutes": _render(root, cfg, day, data["title"], [tuple(x) for x in data["parts"]], data.get("fan_voice")),
           "voice": (dcfg(cfg).get("voice") or (cfg.get("audio") or {}).get("deepdive_voice") or "af_bella"),
           "words": sum(len(str(t).split()) for _, t in data["parts"])}     # voice_wpm() learns from these
    append_jsonl(root / LOG, [out])
    log(f"Deep dive: published '{data['title']}' · {out['minutes']} min")
    return out


HEADINGS = {"why_today": "Why today", "plainly": "Plainly", "evidence": "What the evidence shows",
            "readings": "How people read it", "so_what": "What it means for builders and investors",
            "watch": "What to watch", "steven_take": "Steven's take"}


def written_md(root: Path, day: str, cfg: dict | None = None) -> str:
    """The deep dive as a readable article: the spoken script's sections under plain headings, without the
    spoken opener and sign-off ('' when there is no script). A flagship reads as a conversation under the same
    headings ("**Bella:** ...")."""
    p = root / DIR / f"{day}.script.md"
    if not p.exists():
        return ""
    f = fcfg(cfg or {})
    who = {"host": f["host_name"], "sceptic": f["sceptic_name"]}
    out, last = [], None
    for sec in re.split(r"(?m)^## ", p.read_text("utf-8"))[1:]:
        name, _, body = sec.partition("\n")
        name = name.strip()
        if name.lower() in ("opener", "outro", "intro", "close"):
            continue
        body = body.strip()
        if name == "steven_take":
            body = re.sub(r"^Here's Steven's take\.\s*", "", body)
        if not body:
            continue
        base, _, speaker = name.partition("~")
        if speaker:                                  # a flagship turn
            line = f"**{who.get(speaker, speaker.capitalize())}:** {body}"
            if base == last:
                out[-1] += "\n\n" + line
            else:
                out.append(f"## {HEADINGS.get(base, base.replace('_', ' ').capitalize())}\n\n{line}")
            last = base
            continue
        last = None
        out.append(f"## {HEADINGS.get(name, name.replace('_', ' ').capitalize())}\n\n{body}")
    return "\n\n".join(out)


def episodes_for_feed(root: Path, days: list) -> list:
    """Deep-dive episodes for the site/podcast feed: one per day that has an MP3 (latest record wins)."""
    from .episodes import audio_file, guid
    by_day = {}
    for r in records(root):
        if r.get("status") == "published":
            by_day[r["day"]] = r
    out = []
    for day in days:
        r = by_day.get(day)
        mp3 = root / DIR / f"{day}.mp3"
        if not r or not mp3.is_file():
            continue
        md = (root / DIR / f"{day}.md").read_text("utf-8") if (root / DIR / f"{day}.md").exists() else ""
        key = f"deepdive:{day}"
        label = "Weekly deep dive" if r.get("format") == "flagship" else "Deep dive"
        out.append({"key": key, "day": day, "title": f"{label}: {r.get('title', '')}", "md": md, "mp3": mp3,
                    "written": written_md(root, day),
                    "file": audio_file(root, key), "guid": guid(root, key), "type": "bonus", "time": "06:50:00",
                    "summary": (re.search(r"\*\n\n(.+?)\n", md) or re.search(r"(.+)", r.get("title", ""))).group(1)})
    return out


def podcast_mp3(root: Path, day: str) -> Path:
    return root / "briefings" / f"{day}.podcast.mp3"


def make_podcast(root: Path, cfg: dict, day: str, log=print) -> Path | None:
    """The podcast episode for DAY: briefing + hand-off + deep dive in one file (Steven, 2026-10-19). Only when the
    briefing's audio ends with the hand-off (otherwise the deep dive stays a separate bonus episode). -> path or None."""
    from . import audio, episodes
    b_mp3, d_mp3 = root / "briefings" / f"{day}.mp3", root / DIR / f"{day}.mp3"
    script = root / "briefings" / f"{day}.script.md"
    if not (b_mp3.is_file() and d_mp3.is_file() and script.is_file()):
        return None
    if "takes you through today's deep dive" not in script.read_text("utf-8"):
        log(f"Podcast {day}: the briefing audio has no hand-off; the deep dive stays a separate episode")
        return None
    out = podcast_mp3(root, day)
    minutes = audio.combine([b_mp3, d_mp3], out, title=f"AI Briefing {day} + deep dive",
                            bitrate=(cfg.get("audio") or {}).get("bitrate", "64k"))
    episodes.rebuilt(root, day)                  # a new file for an already-published day is a new episode version
    log(f"Podcast {day}: briefing + deep dive in one episode, {minutes} min")
    return out


def revoice(root: Path, cfg: dict, day: str, log=print) -> dict | None:
    """Re-record DAY's deep dive with the current opener and sign-off (the checked sections are kept as written)."""
    p = root / DIR / f"{day}.parts.json"
    rec = latest(root, day)
    if not p.is_file() or not rec:
        return None
    data = json.loads(p.read_text("utf-8"))
    parts = [tuple(x) for x in data["parts"]]
    flag = rec.get("format") == "flagship"      # 12-20: a daily dive with interjections was revoiced as the "weekly" one
    parts = [("Opener", dive_opener(day, data["title"], cfg, flag, parts))
             if n == "Opener" else
             ("Outro", outro()) if n == "Outro" else (n, t) for n, t in parts]
    data["parts"] = parts
    p.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    out = {**rec, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "published",
           "minutes": _render(root, cfg, day, data["title"], parts), "revoiced": True}
    append_jsonl(root / LOG, [out])
    log(f"Deep dive {day}: re-recorded with the current opener and sign-off, {out['minutes']} min")
    return out


def retake(root: Path, cfg: dict, day: str, text: str, log=print) -> dict | None:
    """Replace (or add) Steven's take in DAY's published deep dive and re-record it (Steven, 2026-10-28: a take
    augmented in the Doc after the episode aired). The written article follows the script. None if no deep dive."""
    from . import takes
    from .audio import script_markdown
    p = root / DIR / f"{day}.parts.json"
    rec = latest(root, day)
    if not p.is_file() or not rec:
        return None
    text = takes.tidy(text)[:TAKE_MAX]
    why = takes.problems(text, cfg)
    if why:
        log(f"Deep dive {day}: the edited take was held back ({'; '.join(why)}); it stays private")
        return None
    data = json.loads(p.read_text("utf-8"))
    parts = [tuple(x) for x in data["parts"]]
    part = ("steven_take", f"Here's {takes.LABEL}. {text}")
    if any(n == "steven_take" for n, _ in parts):
        parts = [part if n == "steven_take" else (n, t) for n, t in parts]
    else:
        i = next((k for k, (n, _) in enumerate(parts) if n == "Outro"), len(parts))
        parts.insert(i, part)
    if parts == [tuple(x) for x in data["parts"]]:
        return rec                                        # nothing changed
    data["parts"] = parts
    p.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    (root / DIR / f"{day}.script.md").write_text(
        script_markdown(f"Deep dive: {data['title']}", parts, {"retake": dt.datetime.now().isoformat(timespec="seconds")}), "utf-8")
    qid = ((rec.get("pick") or {}).get("queue_id") or "")
    if qid:
        with contextlib.suppress(KeyError):
            set_take(root, qid, text)
    out = {**rec, "at": dt.datetime.now().isoformat(timespec="seconds"), "status": "published", "take": True,
           "minutes": _render(root, cfg, day, data["title"], parts), "retake": True}
    append_jsonl(root / LOG, [out])
    log(f"Deep dive {day}: re-recorded with your edited take, {out['minutes']} min")
    return out
