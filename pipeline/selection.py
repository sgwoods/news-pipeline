"""Claude chooses the day's stories (selection review, 2026-11-13).

Until v0.2.60 the pick was mechanical: the cluster model's one-line ranking, then a score (the local model's
importance 1-5 plus a bonus per extra source), then caps. Claude wrote about the stories but never chose them, and the
stories were two-thirds single-source, a third led by a Bluesky post, and the brief's own beats (legal AI, physical
AI, Canadian deals) rarely reached Must read.

Now, after cluster: the top candidates (ranked, with sources, evidence, verdicts, flags and yesterday's edition) go to
the selection model once; it returns Must read, Worth knowing and Money picks with a one-line reason each, the next
five it left out and why, and a note on the lead. Code keeps the guards it always had (grounded, not sponsored, not a
homepage, per-source caps, story fatigue, the capability slot, and now a portfolio/beat slot), demoting rather than
dropping when a pick fails one. If the call fails, the old mechanical select() runs, so a run never depends on it.

Everything the model said is kept in the day's stories record under "selection" (picks, reasons, left out, lead note,
flags) for the dashboard's Selection page and the "left out today" lines in the takes email.
"""
from __future__ import annotations

import re
from collections import Counter

from . import editorial
from .editorial import _KIND_WORD, claim_of, display_name, headline_of, verdict_line, weak_lead  # noqa: F401
from .stages import prompt, _ask

POST_HOSTS = ("bsky.app", "x.com", "twitter.com", "nitter", "xcancel")


def post_only(s: dict) -> bool:
    """The story's lead is a social post with no article behind it (a Bluesky teaser of a paywalled report, say)."""
    r = s.get("lead") or {}
    if r.get("source_kind") not in ("bluesky", "x", "shared"):
        return False
    try:
        u = editorial._cite_url(r)
    except (KeyError, TypeError):
        u = r.get("url", "")
    return any(h in (u or "") for h in POST_HOSTS) or not str(u).startswith("http")


def is_beat(s: dict, cfg: dict) -> str:
    """'portfolio' / 'beat' when the lead comes from a portfolio source or a configured beat source (legal AI, robotics,
    Canadian startups: analysis.filter_keep_sources), else ''."""
    r = s.get("lead") or {}
    flags = {str(f).upper() for f in (r.get("flags") or [])}
    if flags & {str(f).upper() for f in cfg.get("filter_keep_flags", ["PORTFOLIO"])}:
        return "portfolio"
    if (r.get("person") or "") in set(cfg.get("filter_keep_sources") or []):
        return "beat"
    return ""


def flags_for(s: dict, cfg: dict) -> list:
    out = []
    if editorial.one_source(s):
        out.append("single-source")
    if post_only(s):
        out.append("post-only lead")
    if s.get("wire_only"):
        out.append("wire-only")
    w = weak_lead(s)
    if w:
        out.append(f"weak lead: {w}")
    if not (s.get("evidence") or {}).get("grounded", True):
        out.append("not grounded (commentary only)")
    if s.get("thread_day", 1) > 1 or s.get("continues_day"):
        out.append(f"continues: day {s.get('thread_day') or s.get('continues_day')}")
    b = is_beat(s, cfg)
    if b:
        out.append(f"{b} source")
    lv = [((r.get("interest") or {}).get("level")) for r in (s.get("records") or [s["lead"]])]
    if "high" in lv or "some" in lv:              # Slack channel engagement (counts only); never mentioned in text
        out.append(f"internal interest: {'high' if 'high' in lv else 'some'}")
    if (s["lead"].get("tag") or "") == "SUMMARY ONLY" and len(s.get("ids") or []) == 1:
        out.append("headline-only (full text not read)")
    return out


def candidate_block(n: int, s: dict, cfg: dict) -> str:
    r = s["lead"]
    recs = s.get("records") or [r]
    srcs = ", ".join(dict.fromkeys(display_name(x) for x in recs))[:160]
    imp = r.get("importance") or 0
    v = verdict_line(r)
    fl = flags_for(s, cfg)
    return (f"[{n}] {s.get('headline') or headline_of(r)}\n"
            f"    sources ({len(recs)}): {srcs}\n"
            f"    claim: {editorial._words(claim_of(r), 45)}\n"
            f"    so what: {editorial._words(r.get('so_what') or '', 30)}\n"
            f"    importance (local model): {imp} | {editorial.evidence_prompt_line(s).strip()}\n"
            + (f"    verdict: {v}\n" if v else "")
            + (f"    flags: {'; '.join(fl)}\n" if fl else ""))


def candidates(stories: list, cfg: dict, n: int = 25) -> list:
    """The stories the selection model sees: the top N by the existing order (cluster rank, then score), plus any
    beat/portfolio story with importance >= 3 that the order left below the cut (so the brief's own ground is at
    least considered)."""
    top = list(stories[:n])
    seen = {id(s) for s in top}
    for s in stories[n:]:
        if is_beat(s, cfg) and (s["lead"].get("importance") or 0) >= 3 and id(s) not in seen:
            top.append(s)
            seen.add(id(s))
    return top[: n + 5]


def _earlier_block(earlier: list) -> str:
    if not earlier:
        return ""
    return "YESTERDAY AND BEFORE (the last editions' stories; a candidate that continues one needs a new fact to lead):\n" + \
        "\n".join(f"  {x['day']} · {x['headline']}" for x in earlier[:25]) + "\n"


def run_select(llm, stories: list, system: str, cfg: dict, log, earlier: list | None = None,
               views: list | None = None, profile: dict | None = None) -> tuple:
    """-> (sel, record, errors). sel has the same shape as editorial.select(); record is what the model said
    (for the Selection page) or {} when the mechanical selector was used."""
    from . import houseviews
    acfg = cfg.get("analysis") or cfg
    p = profile or {}
    max_must = int(p.get("max_must_read", acfg.get("max_must_read", 5)))
    max_worth = int(p.get("max_worth_knowing", acfg.get("max_worth_knowing", 5)))
    max_money = int(acfg.get("max_money", 5))
    cands = candidates(stories, acfg, int(acfg.get("select_candidates", 25)))
    tmpl, version = prompt("select")
    e = {**editorial.EDITORIAL_DEFAULTS, **(cfg.get("editorial") or {})}
    house_rule = ("House views (listed below): when two candidates are equal, prefer the one a house view has something "
                  "to say about." if views else "")
    user = (tmpl.replace("{{audience}}", e["audience"]).replace("{{max_must}}", str(max_must))
            .replace("{{max_worth}}", str(max_worth)).replace("{{max_money}}", str(max_money))
            .replace("{{house_rule}}", house_rule).replace("{{house_views}}", houseviews.prompt_block(views or []))
            .replace("{{earlier}}", _earlier_block(earlier or []))
            .replace("{{candidates}}", "\n".join(candidate_block(i, s, acfg) for i, s in enumerate(cands, 1))))
    try:
        out = _ask(llm, system, user, 1200)
        picks = _parse(out, len(cands))
    except Exception as ex:  # noqa: BLE001 - the run never depends on this call
        log.warning("selection: %s; using the mechanical selector", str(ex)[:200])
        sel = editorial.select(stories, acfg)
        return sel, {"model": getattr(llm, "label", "?"), "prompt": version, "fallback": str(ex)[:200]}, [f"selection: {ex}"[:300]]
    sel = apply(picks, cands, stories, acfg, log)
    rec = {"model": getattr(llm, "label", "?"), "prompt": version, "lead_note": picks.get("lead_note", ""),
           "candidates": [{"n": i, "headline": s.get("headline") or headline_of(s["lead"]), "key": s.get("key"),
                           "flags": flags_for(s, acfg), "importance": s["lead"].get("importance"),
                           "sources": len(s.get("ids") or []), "fate": s.get("fate", "more"),
                           "why": s.get("pick_reason", "")} for i, s in enumerate(cands, 1)],
           "left_out": [{"n": x["n"], "headline": cands[x["n"] - 1].get("headline") or headline_of(cands[x["n"] - 1]["lead"]),
                         "why": x["why"]} for x in picks.get("left_out", []) if 1 <= x["n"] <= len(cands)]}
    return sel, rec, []


def _parse(out: dict, n: int) -> dict:
    def rows(key):
        res, seen = [], set()
        for x in out.get(key) or []:
            if not isinstance(x, dict):
                continue
            try:
                k = int(x.get("n"))
            except (TypeError, ValueError):
                continue
            if 1 <= k <= n and k not in seen:
                seen.add(k)
                res.append({"n": k, "why": editorial._one_line(str(x.get("why", "")))[:160]})
        return res
    if not isinstance(out, dict) or not out.get("must"):
        raise ValueError("selection returned no Must read picks")
    return {"must": rows("must"), "worth": rows("worth"), "money": rows("money"), "left_out": rows("left_out"),
            "lead_note": editorial._one_line(str(out.get("lead_note", "")))[:240]}


def apply(picks: dict, cands: list, stories: list, cfg: dict, log) -> dict:
    """The model's picks through the code guards: a Must read that is wire-only, ungrounded, weak-lead or post-only is
    demoted to Worth knowing with the reason appended; per-source caps hold; everything unpicked falls to Money / In
    brief by the old rules; then the capability slot and the portfolio/beat slot."""
    max_must, max_worth = int(cfg.get("max_must_read", 5)), int(cfg.get("max_worth_knowing", 5))
    max_brief, max_money = int(cfg.get("max_in_brief", 8)), int(cfg.get("max_money", 5))
    per_source, per_edition = int(cfg.get("max_stories_per_source", 2)), int(cfg.get("max_items_per_source", 3))
    must, worth, money, brief = [], [], [], []
    used, total, taken = Counter(), Counter(), set()

    def source_ok(s):
        single = editorial.one_source(s)
        primary = s["names"][0]
        return not (single and (used[primary] >= per_source or total[primary] >= per_edition))

    def edition_ok(s):                                  # the per-edition cap holds in Money and In brief too (12-20)
        return not (editorial.one_source(s) and total[s["names"][0]] >= per_edition)

    def take(s, where, why):
        s["pick_reason"], s["fate"] = why, where
        taken.add(id(s))
        if editorial.one_source(s):
            used[s["names"][0]] += 1
            total[s["names"][0]] += 1
        {"must": must, "worth": worth, "money": money, "brief": brief}[where].append(s)

    for x in picks["must"]:
        s = cands[x["n"] - 1]
        if id(s) in taken:
            continue
        bad = []
        if s.get("wire_only"):
            bad.append("wire-only")
        if not (s.get("evidence") or {}).get("grounded", True):
            bad.append("not grounded")
        w = weak_lead(s)
        if w:
            s["weak_lead"] = w
            bad.append(w)
        if post_only(s):
            bad.append("post-only lead")
        if not source_ok(s):
            bad.append("source cap")
        if bad or len(must) >= max_must:
            if len(worth) < max_worth:
                take(s, "worth", f"{x['why']} (held at Worth knowing: {', '.join(bad) or 'Must read is full'})")
                log.info("selection: %s held at Worth knowing: %s", (s.get("headline") or "")[:60], ", ".join(bad) or "full")
            continue
        take(s, "must", x["why"])
    for x in picks["worth"]:
        s = cands[x["n"] - 1]
        if id(s) in taken or len(worth) >= max_worth or not source_ok(s):
            continue
        take(s, "worth", x["why"])
    for x in picks["money"]:
        s = cands[x["n"] - 1]
        if id(s) in taken or len(money) >= max_money or not edition_ok(s):
            continue
        take(s, "money", x["why"])
    for x in picks.get("left_out", []):
        s = cands[x["n"] - 1]
        if id(s) not in taken:
            s["left_out_reason"] = x["why"]
    more = 0
    for s in stories:                                   # the rest, by the old rules
        if id(s) in taken:
            continue
        imp = s["lead"].get("importance") or 0
        if not edition_ok(s):                           # over the per-edition cap: dashboard only
            more += 1
        elif len(money) < max_money and imp >= 2 and editorial.is_money(s):
            take(s, "money", "deal (by rule)")
        elif len(brief) < max_brief and imp >= 2:
            take(s, "brief", "")
        else:
            more += 1
    editorial.capability_slot(must, worth, max_must)
    beat_slot(must, worth, brief, max_must, cfg)
    return {"must": must, "worth": worth, "brief": brief, "money": money, "more": more}


def beat_slot(must: list, worth: list, brief: list, max_must: int, cfg: dict) -> str:
    """One story from the brief's own ground (a portfolio or beat source: legal AI, physical AI, Canadian startups)
    among the Must reads when a grounded one with importance >= 3 waits in Worth knowing or In brief and none is in
    Must. A story the model explicitly left out (with a reason) is respected and never promoted."""
    if not must or any(is_beat(s, cfg) for s in must):
        return ""
    pool = [(s, worth) for s in worth] + [(s, brief) for s in brief]
    cands = [(s, where) for s, where in pool if is_beat(s, cfg) and (s["lead"].get("importance") or 0) >= 3
             and (s.get("evidence") or {}).get("grounded", True) and not weak_lead(s) and not post_only(s)
             and not s.get("left_out_reason")]
    if not cands:
        return ""
    best, where = cands[0]
    where.remove(best)
    if len(must) >= max_must:
        moved = must.pop()
        moved["fate"] = "worth"
        worth.insert(0, moved)
    best["beat_slot"] = True
    best["fate"] = "must"
    best["pick_reason"] = (best.get("pick_reason", "") + " (beat slot: the brief's own ground)").strip()
    must.append(best)
    return best.get("headline") or ""


def day_view(root, paths: dict, day: str) -> dict:
    """What the dashboard's Selection page shows for DAY: the selection record (picks, reasons, left out) from the
    day's stories file and, from the summaries, the items kept without the filter, rescued, and dropped."""
    import json
    from pathlib import Path as _P
    from .archive import read_jsonl
    sel, fallback = {}, ""
    sp = _P(root) / "data" / "stories" / f"{day}.jsonl"
    if sp.exists():
        recs = read_jsonl(sp)
        if recs:
            sel = recs[-1].get("selection") or {}
            fallback = sel.get("fallback", "") if sel else ""
            if sel and sel.get("fallback"):
                sel = {}
    protected, rescued, dropped = [], [], []
    sm = _P(paths.get("summaries", _P(root) / "data" / "summaries")) / f"{day}.jsonl"
    seen = set()
    for r in (read_jsonl(sm) if sm.exists() else []):
        if r.get("id") in seen:
            continue
        seen.add(r.get("id"))
        row = {"id": r.get("id"), "person": r.get("person", ""), "title": (r.get("title") or r.get("headline") or "")[:140],
               "url": r.get("url", ""), "reason": r.get("filter_reason", ""), "rule": False}
        reason = row["reason"] or ""
        if r.get("keep") is False:
            row["rule"] = any(k in reason for k in ("duplicate", "excluded URL", "empty", "own LinkedIn", "no real text"))
            dropped.append(row)
        elif reason.startswith("kept without the model filter"):
            row["reason"] = reason.split(":", 1)[-1].strip()
            protected.append(row)
        elif reason.startswith("rescued"):
            row["reason"] = reason.split(":", 1)[-1].strip()
            rescued.append(row)
    return {"sel": sel, "fallback": fallback, "protected": protected, "rescued": rescued, "dropped": dropped,
            "model_drops": sum(1 for d in dropped if not d["rule"]), "rule_drops": sum(1 for d in dropped if d["rule"])}


# ---------- structure (weekly review 12-25, problems #4 and #5): Must read floor and integrity, freshness ----------

MIN_MUST = 1                     # a day always has at least one Must read (12-25 ran "0 must, 5 worth": no Our read)
AIM_MUST = 2                     # two when enough eligible stories exist
STAMP_DAYS = 2                   # a source 48 hours or more old is dated in print and in the script


def basis(s: dict) -> int:
    """How many primary sources, reports or hands-on tests stand behind the story (the unprofiled-source loophole in
    evidence()['grounded'] does not count: 12-23 #2 rested a Must read on The Neuron's summary)."""
    ev = s.get("evidence")
    if ev is None:
        from . import profiles
        ev = profiles.evidence(s.get("records") or [s["lead"]])
    return int(ev.get("primary", 0)) + int(ev.get("reports", 0)) + int(ev.get("tested", 0))


def must_problem(s: dict) -> str:
    """Why a story can't stand as a Must read ('' if it can): a weak or post-only lead, commentary only, or no
    primary source, report or hands-on test behind it (a summary only)."""
    if s.get("weak_lead") or weak_lead(s):
        return "weak lead"
    if post_only(s):
        return "post-only lead"
    if not (s.get("evidence") or {}).get("grounded", True):
        return "not grounded (commentary only)"
    if basis(s) < 1:
        return "no primary source, report or hands-on test (a summary only)"
    return ""


def _headline_only(s: dict) -> bool:
    return (s["lead"].get("tag") or "") == "SUMMARY ONLY" and len(s.get("ids") or []) <= 1


def _tier(s: dict) -> int:
    """0 best .. 3 last resort, for choosing a Must read from what the picks left behind."""
    if weak_lead(s):
        return 3
    ok = (s.get("evidence") or {}).get("grounded", True) and not post_only(s)
    if ok and basis(s) >= 1:
        return 1 if _headline_only(s) else 0
    return 2 if ok else 3


def _parse_day(x):
    import datetime as dt
    try:
        return dt.date.fromisoformat(str(x or "")[:10])
    except ValueError:
        return None


def stamp_old(stories: list, day: str, days: int = STAMP_DAYS) -> list:
    """Items whose source is `days` or more old get s['stale_from'] (the date), which the written render prints as
    'from Fri Dec 18' and the script is told to say. Never overwrites a date linkhygiene already set. -> headlines."""
    d = _parse_day(day)
    out = []
    for s in stories:
        if s.get("stale_from") or not d:
            continue
        p = _parse_day(s.get("published") or (s.get("lead") or {}).get("published"))
        if p and (d - p).days >= days:
            s["stale_from"] = p.isoformat()
            out.append(s.get("headline") or "")
    return out


def no_change(s: dict, prior: list) -> bool:
    """A story that ran in an earlier edition and brings no record that edition did not already have."""
    ids = set(s.get("ids") or [])
    seen, hit = set(), False
    for rec in prior:
        for x in rec.get("stories", []):
            xi = set(x.get("ids") or [])
            if xi & ids:
                hit = True
                seen |= xi
    return bool(ids) and hit and ids <= seen


def _hold(s: dict, sel: dict, max_worth: int, why: str) -> None:
    s["fate"] = "worth"
    s["pick_reason"] = f"{s.get('pick_reason', '')} (held at Worth knowing: {why})".strip()
    sel["worth"].insert(0, s)
    while len(sel["worth"]) > max_worth:
        o = sel["worth"].pop()
        o["fate"] = "brief"
        sel["brief"].insert(0, o)


def enforce(sel: dict, stories: list, cfg: dict, log=None, stories_dir=None, day: str = "") -> dict:
    """The structure rules, after the picks (model or mechanical) and before the editorial writes:
    1. a day-2+ story with no new record goes to In brief as 'No change: ...';
    2. a Must read with no primary source, report or hands-on test is held at Worth knowing;
    3. the Must read floor: at least MIN_MUST (aim AIM_MUST), taken from what the picks left, best evidence first;
    4. sources 48 hours or more old are date-stamped.
    -> what it did (also kept in sel['structure'])."""
    acfg = cfg.get("analysis") or cfg
    max_must, max_worth = int(acfg.get("max_must_read", 5)), int(acfg.get("max_worth_knowing", 5))
    floor = int(acfg.get("min_must_read", MIN_MUST))
    aim = max(floor, int(acfg.get("aim_must_read", AIM_MUST)))
    say = log.info if log else (lambda *a: None)
    did = {"no_change": [], "held": [], "floor": [], "stamped": []}
    for k in ("must", "worth", "brief", "money"):
        sel.setdefault(k, [])
    if stories_dir and day:
        from . import editorial
        prior = editorial.latest_story_records(stories_dir, day, int(acfg.get("thread_days", 7)))
        for k in ("must", "worth"):
            for s in list(sel[k]):
                if no_change(s, prior):
                    sel[k].remove(s)
                    s["headline"] = "No change: " + re.sub(r"^No change: ", "", s.get("headline") or headline_of(s["lead"]))
                    s["fate"], s["no_change"] = "brief", True
                    sel["brief"].insert(0, s)
                    did["no_change"].append(s["headline"])
                    say("structure: %s (no new record since an earlier edition)", s["headline"][:70])
    for s in list(sel["must"]):
        why = must_problem(s)
        if why:
            sel["must"].remove(s)
            _hold(s, sel, max_worth, why)
            did["held"].append({"headline": s.get("headline", ""), "why": why})
            say("structure: %s held at Worth knowing: %s", (s.get("headline") or "")[:60], why)
    if len(sel["must"]) < aim:
        pool = [(0, i, s, "worth") for i, s in enumerate(sel["worth"])]
        pool += [(1, i, s, k) for k in ("money", "brief") for i, s in enumerate(sel[k])]
        placed = {id(s) for _, _, s, _ in pool} | {id(s) for s in sel["must"]}
        pool += [(2, i, s, "more") for i, s in enumerate(stories) if id(s) not in placed]
        pool = [p for p in pool if not p[2].get("no_change")]
        ranked = sorted(pool, key=lambda p: (_tier(p[2]), bool(p[2].get("left_out_reason")), p[0], p[1]))
        good = [p for p in ranked if _tier(p[2]) <= 1 and (p[2]["lead"].get("importance") or 0) >= 3]
        want = floor - len(sel["must"])
        if len(sel["must"]) + len(good) >= aim:
            want = aim - len(sel["must"])
        for _, _, s, k in ranked:
            if want <= 0 or len(sel["must"]) >= max_must:
                break
            if k in sel and s in sel[k]:
                sel[k].remove(s)
            s["fate"], s["must_floor"] = "must", True
            s["pick_reason"] = (s.get("pick_reason", "") + " (Must read floor: best-evidenced story left)").strip()
            sel["must"].append(s)
            want -= 1
            did["floor"].append(s.get("headline") or "")
            say("structure: Must read floor took %s", (s.get("headline") or "")[:70])
    did["stamped"] = stamp_old(sel["must"] + sel["worth"] + sel["money"] + sel["brief"], day)
    sel["structure"] = did
    return did


_MUST_SEC = re.compile(r"(?ms)^## Must read\n(.*?)(?=^## |^---\s*$|\Z)")
_BLOCK = re.compile(r"(?ms)^### (\d+)\. (.*?)(?=^### |\Z)")


def repair_must(md: str, sel: dict) -> tuple:
    """The safety net on the written edition (12-19 #1 had no What happened; 12-19 #2 and 12-23 #1 had no Sources
    line). Every Must read block gets both lines, rebuilt from the story it came from; a block that can't be repaired
    (no text to say what happened, no link to cite) moves to Worth knowing as one line, keeping its number.
    -> (md, {"repaired": [...], "demoted": [...]})."""
    from . import editorial
    out = {"repaired": [], "demoted": []}
    m = _MUST_SEC.search(md or "")
    if not m:
        return md, out
    must = sel.get("must") or []
    demoted_lines, blocks = [], []
    for b in _BLOCK.finditer(m.group(1)):
        n = int(b.group(1))
        text = b.group(0)
        s = must[n - 1] if 0 < n <= len(must) else None
        head = b.group(2).splitlines()[0].strip()
        has_what = "- **What happened:**" in text
        has_src = "- **Sources:**" in text
        if has_what and has_src:
            blocks.append(text)
            continue
        what = ""
        links = ""
        if s:
            what = editorial._md(s.get("what_happened") or editorial.claim_of(s["lead"]) or "")
            recs = s.get("records") or [s["lead"]]
            shown = [x for x in recs if editorial._cite_url(x)][:4]
            links = " · ".join(editorial._link(x, f"{editorial._cite_label(x)}: {editorial._words(headline_of(x), 8)}")
                               for x in shown)
        if not has_what and not what:
            what = ""
        if (not has_what and not what) or (not has_src and not links):
            line = f"- **{n}. {head if head[-1:] in '.?!' else head + '.'}** " + (what or "") + \
                   (f" ({links})" if links else "")
            demoted_lines.append(line.rstrip())
            out["demoted"].append(head)
            continue
        lines = text.rstrip("\n").split("\n")
        if not has_what:
            at = next((i for i, ln in enumerate(lines) if ln.startswith("- **")), len(lines))
            lines.insert(at, f"- **What happened:** {what}")
            out["repaired"].append(f"{head}: What happened")
        if not has_src:
            lines.append(f"- **Sources:** {links}")
            out["repaired"].append(f"{head}: Sources")
        blocks.append("\n".join(lines) + "\n\n")
    if not out["repaired"] and not out["demoted"]:
        return md, out
    body = "".join(x if x.endswith("\n\n") else x.rstrip("\n") + "\n\n" for x in blocks)
    new_must = f"## Must read\n\n{body}" if blocks else ""
    md = md[:m.start()] + new_must + md[m.end():]
    if demoted_lines:
        w = re.search(r"(?ms)^## Worth knowing\n\n(.*?)(?=^## |^---\s*$|\Z)", md)
        if w:
            md = md[:w.start(1)] + "\n".join(demoted_lines) + "\n" + md[w.start(1):]
        else:
            anchor = re.search(r"(?m)^## (?:Recommended reading|Money|In brief|Open questions)|^---\s*$", md)
            at = anchor.start() if anchor else len(md)
            md = md[:at] + "## Worth knowing\n\n" + "\n".join(demoted_lines) + "\n\n" + md[at:]
    return md, out
