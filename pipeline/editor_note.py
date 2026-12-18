"""Steven's private editor's note: the deep-dive queue, the new suggestions and watchlist mentions.

Since 12-15 (Steven: "sure do them together") it rides in the 15:30 draft email of tomorrow's deep dive
(email.editor_note: "draft", the default; see with_draft / fold). When no draft email goes out at 15:30 the note
is sent on its own then (after_draft). email.editor_note: true keeps the old separate note after the morning
email; false turns it off. ONLY to email.test_to (Steven), through the same Apps Script as the newsletter. It is a read-out: changes happen on the dashboard (Deep dives page: the top of Up next is what
airs next; Watchlist page). Nothing in it is published.
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
from pathlib import Path

STAMP = "data/state/editor-note.json"


def note_needle(target: str) -> str:
    """The subject words of the note about TARGET's deep dive (sent the day before): replies to it are matched on
    them, so a "B: <brief>" reply reaches the editor before the afternoon draft (pipeline/takes.fetch_dd_brief)."""
    d = dt.date.fromisoformat(target)
    return f"for you: tomorrow's deep dive ({d.strftime('%a %b')} {d.day})"


def build(root: Path, cfg: dict, day: str, new_mentions: list | None = None) -> dict:
    """The note on its own (the morning note before 12-15, and the 15:30 fallback when no draft email goes out)."""
    L, H, nxt = _sections(root, cfg, day, new_mentions, with_draft=False)
    tomorrow = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    subject = f"AI Briefing · {note_needle(tomorrow)}" + (f": {nxt['topic']}" if nxt else "")
    html = ('<!doctype html><html><body style="font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;'
            'max-width:640px;margin:0 auto;padding:16px;color:#111">' + "".join(H) + "</body></html>")
    return {"subject": subject[:150], "html": html, "text": "\n".join(L).strip()}


def _sections(root: Path, cfg: dict, day: str, new_mentions: list | None, with_draft: bool) -> tuple:
    """(text lines, html parts, tomorrow's pick). WITH_DRAFT (12-15): the note rides in the 15:30 draft email, which
    already is tomorrow's deep dive, so its own "Tomorrow's deep dive" section is left out and Up next is the queue
    after tomorrow."""
    from . import deepdive, notrelevant, watchlist
    from . import localport
    dash = localport.url()
    up = deepdive.queued(root)
    today_dd = next((r for r in reversed(deepdive.records(root)) if r.get("day") == day), None)
    sugg = sorted([x for x in deepdive.load_queue(root) if x["status"] == "suggested" and x.get("source_day") == day],
                  key=lambda x: -(x.get("strength") or 0))[:4]
    if new_mentions is None:
        since = (dt.datetime.now() - dt.timedelta(hours=24)).isoformat(timespec="seconds")
        new_mentions = [m for m in watchlist.mentions(root, 3) if m.get("found", "") >= since]
    hid, pairs = notrelevant.hidden(root)              # marked "not relevant" (12-14): not shown again
    new_mentions = [m for m in new_mentions if m.get("id") not in hid
                    and (str(m.get("company", "")).lower(), m.get("url")) not in pairs]
    L, H = [], []

    def sec(title):
        L.append(f"\n{title.upper()}")
        H.append(f'<h3 style="margin:18px 0 6px;font-size:15px">{htmllib.escape(title)}</h3>')

    page = "{{SCRIPT}}?action=queue&t={{OWNER}}"       # filled in by the mail script, for Steven's address only
    from urllib.parse import quote
    LABELS = {"next": "Make this next", "up": "↑ Move up", "down": "↓ Move down", "queue": "＋ Add to Up next",
              "take": "✍ Add your take", "brief": "✎ Brief the editor", "dismiss": "✕ Dismiss",
              "suggest": "Suggest as a deep dive", "irrelevant": "✕ Not relevant"}

    def link(op, qid="", topic=""):
        qid = "" if op == "suggest" else qid        # "suggest" opens the add form; "irrelevant" asks why (12-14)
        return page + (f"&pick={qid}" if qid else "") + f"&op={op}" + (f"&topic={quote(topic[:200])}" if topic else "")

    def item(text, sub="", ops=(), qid="", take="", topic=""):
        """Every topic gets its own buttons: each opens the queue page with that one change ready (one tap)."""
        links = [(LABELS[o], link(o, qid, topic)) for o in ops]
        L.append(f"- {text}" + (f"\n  {sub}" if sub else "") + (f"\n  Your take: {take}" if take else "")
                 + "".join(f"\n  {lab}: {u}" for lab, u in links))
        btns = "".join(f'<a href="{htmllib.escape(u)}" style="display:inline-block;margin:4px 6px 0 0;padding:5px 12px;'
                       f'border-radius:999px;background:{"#0b6b46" if o in ("next", "take") else "#9a3412" if o == "irrelevant" else "#374151"};color:#fff;'
                       f'text-decoration:none;font-size:13px">{htmllib.escape(lab)}</a>'
                       for o, (lab, u) in zip(ops, links))
        H.append(f'<p style="margin:0 0 10px"><b>{htmllib.escape(text)}</b>'
                 + (f'<br><span style="color:#555">{htmllib.escape(sub)}</span>' if sub else "")
                 + (f'<br><span style="color:#0b6b46">Your take: {htmllib.escape(take)}</span>' if take else "")
                 + (f"<br>{btns}" if btns else "") + "</p>")

    if with_draft:
        _queue_after_tomorrow(up, sec, item)
        nxt = None
    else:
        nxt = _tomorrow(cfg, day, up, sec, item, L, H)
    _rest(day, sugg, today_dd, new_mentions, sec, item, L, H, notrelevant, watchlist)
    if with_draft:                                     # tomorrow's chart-of-the-day candidate (chartday.py, 12-15)
        try:
            from .chartday import preview_line
            cl = preview_line(root, cfg, day)
        except Exception:  # noqa: BLE001 - a hint never stops the email
            cl = ""
        if cl:
            sec("Chart of the day")
            L.append(f"- {cl}")
            H.append(f'<p style="margin:0 0 10px">{htmllib.escape(cl)}</p>')
    _footer(page, dash, L, H, "this email" if with_draft else "this note")
    return L, H, nxt


def _queue_after_tomorrow(up, sec, item):
    sec("Up next, after tomorrow")
    if not up:
        item("Nothing queued yet", "The next run picks the best of the suggestions.")
    for n, x in enumerate(up[:8]):              # the same buttons as the note had ("brief" for the next to air)
        mid = ("down",) if n < len(up) - 1 else ()
        ops = (("take", "brief") + mid if n == 0
               else ("next",) + (("up",) if n > 1 else ()) + mid + ("take",)) + ("dismiss",)
        item(x["topic"], x.get("why_today") or x.get("angle", ""), ops, x["id"], x.get("take", ""))


def _tomorrow(cfg, day, up, sec, item, L, H):
    from . import deepdive
    nxt = up[0] if up else None
    tomorrow = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    sec("Tomorrow's deep dive: the weekly flagship (two voices, about 22 minutes)" if deepdive.is_flagship(cfg, tomorrow)
        else "Tomorrow's deep dive")
    if nxt:
        item(nxt["topic"], nxt.get("why_today") or nxt.get("angle", ""),
             ("take", "brief", "down", "dismiss") if len(up) > 1 else ("take", "brief", "dismiss"), nxt["id"], nxt.get("take", ""))
        L.append('  Brief for the editor: reply to this note with "B: what the episode should be about" before the '
                 "15:30 draft and the draft is written from it.")
        H.append('<p style="margin:0 0 8px;color:#555;font-size:13px">Brief for the editor: reply to this note with '
                 '"B: what the episode should be about" before the 15:30 draft and the draft is written from it.</p>')
        if nxt.get("auto"):
            L.append("  (Claude's pick: nothing was queued. Change it below or on the queue page.)")
            H.append('<p style="margin:0 0 8px;color:#555">Claude\'s pick: nothing was queued. Change it below or on the queue page.</p>')
        H.append('<p style="margin:0 0 8px;color:#555;font-size:13px">Your take is read verbatim as "Steven\'s take" at the '
                 'end of the deep dive (site and podcast), after the same privacy check as your morning takes.</p>')
    else:
        item("Nothing queued yet", "Tomorrow's run picks the best of the morning's suggestions.")
    if len(up) > 1:
        sec("Then")
        for n, x in enumerate(up[1:8], 1):
            ops = ("next",) + (("up",) if n > 1 else ()) + (("down",) if n < len(up) - 1 else ()) + ("take", "dismiss")
            item(x["topic"], x.get("why_today", ""), ops, x["id"], x.get("take", ""))
    return nxt


def _rest(day, sugg, today_dd, new_mentions, sec, item, L, H, notrelevant, watchlist):
    if sugg:
        sec("New suggestions today")
        for x in sugg:
            tag = f" · suggested by {x['suggested_by']}" if x.get("suggested_by") else f" (strength {x.get('strength', '?')})"
            item(f"{x['topic']}{tag}", x.get("why_today", ""),
                 ("next", "queue", "take", "dismiss", "irrelevant"), x["id"], x.get("take", ""))
    if today_dd:
        sec("Today's deep dive")
        t = today_dd.get("title") or (today_dd.get("pick") or {}).get("topic") or "none"
        item(t, f"{today_dd.get('status')}" + (f": {today_dd.get('reason')}" if today_dd.get("reason") else ""),
             ("suggest",), topic=f"Follow-up: {t}" if t != "none" else "")
    if new_mentions:
        sec("Watchlist: new mentions")
        for m in new_mentions[:12]:
            mid = m.get("id") or watchlist._mid(m["company"] + "|" + (m.get("person") or m.get("competitor") or ""), m["url"])
            item(f"{m['company']}: {m['title'] or m['url']}", f"{m['source']} · {m.get('via', '')} · {m['url']}",
                 ("suggest", "irrelevant"), notrelevant.MENTION_PREFIX + mid,
                 topic=f"{m['company']}: {m['title'] or ''}".strip(": "))
        L.append(f"  Not relevant? The button asks why ({notrelevant.WHY_PROMPT}; optional): the news filter learns from it.")
        H.append(f'<p style="margin:0 0 8px;color:#555;font-size:13px">Not relevant? The button asks why '
                 f'({htmllib.escape(notrelevant.WHY_PROMPT)}; optional): the news filter learns from it.</p>')


def _footer(page, dash, L, H, what):
    L.append(f"\nReorder, dismiss or suggest topics (from any device): {page}")
    L.append(f"On your Mac: {dash}/deep-dives · Watchlist: {dash}/watchlist")
    H.append(f'<p style="margin:16px 0 0"><a href="{htmllib.escape(page)}" style="display:inline-block;padding:9px 16px;'
             f'border-radius:999px;background:#111;color:#fff;text-decoration:none;font-size:14px">'
             f'Reorder or suggest topics</a></p>'
             f'<p style="margin:12px 0 0;color:#555;font-size:13px">Changes apply at the next morning run. On your Mac: '
             f'<a href="{dash}/deep-dives">Deep dives</a> · <a href="{dash}/watchlist">Watchlist</a>. '
             f'Only you receive {what}.</p>')


def sent_today(root: Path, day: str) -> bool:
    try:
        return json.loads((root / STAMP).read_text("utf-8")).get("day") == day
    except (OSError, json.JSONDecodeError):
        return False


def send(root: Path, cfg: dict, day: str, new_mentions: list | None = None, force: bool = False) -> dict:
    from .mailer import call, ecfg
    to = ecfg(cfg).get("test_to") or ""
    if not to:
        return {"ok": False, "error": "email.test_to is not set"}
    if sent_today(root, day) and not force:
        return {"ok": True, "skipped": "already sent today"}
    msg = build(root, cfg, day, new_mentions)
    for k in ("html", "text"):
        msg[k] = _defuse(msg[k])
    _push_queue(root, cfg)
    out = call(cfg, "send", subject=msg["subject"], html=msg["html"], text=msg["text"], to=to)
    if out.get("ok"):
        from . import ntfy
        ntfy.notify(cfg, "AI Briefing · tomorrow's deep dive", "The evening note is out: pick what airs next, add "
                    "your take or a topic.", click=ntfy.owner_link(cfg, "q"), tags=("night_with_stars",), root=root)
    mark_sent(root, day, bool(out.get("ok")))
    return {"ok": bool(out.get("ok")), "subject": msg["subject"]}


PAGE = "{{SCRIPT}}?action=queue&t={{OWNER}}"


def _defuse(s: str) -> str:
    """Content defused; only the note's own queue links keep their placeholders."""
    from .mailer import defuse
    return defuse(s.replace(PAGE, "\x00PAGE\x00").replace(PAGE.replace("&", "&amp;"), "\x00PAGEH\x00")) \
        .replace("\x00PAGE\x00", PAGE).replace("\x00PAGEH\x00", PAGE.replace("&", "&amp;"))


def _push_queue(root: Path, cfg: dict) -> None:
    from .mailer import call
    try:                                         # the queue page shows this snapshot
        from .deepdive import snapshot
        call(cfg, "setqueue", items=json.dumps(snapshot(root), ensure_ascii=False))
    except Exception:  # noqa: BLE001 - the email still goes out; the page shows the previous snapshot
        pass


def mark_sent(root: Path, day: str, ok: bool, **extra) -> None:
    p = root / STAMP
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"day": day, "at": dt.datetime.now().isoformat(timespec="seconds"), "ok": ok, **extra}) + "\n")


# --- 12-15: the note folded into the 15:30 draft email ------------------------------------------------------------

def mode(cfg: dict) -> str:
    """email.editor_note: "draft" (default: in the 15:30 draft email), true / "morning" (a separate note after the
    morning email, as before 12-15), false (none)."""
    v = (cfg.get("email") or {}).get("editor_note", "draft")
    if v is True or str(v).lower() == "morning":
        return "morning"
    return "draft" if v and str(v).lower() != "false" else "off"


def in_morning(cfg: dict) -> bool:
    """Does the morning run (or the held-back retry) send the separate note?"""
    return mode(cfg) == "morning"


def _last_at(root: Path) -> str:
    try:
        return str(json.loads((root / STAMP).read_text("utf-8")).get("at") or "")
    except (OSError, json.JSONDecodeError):
        return ""


def fresh_mentions(root: Path) -> list:
    """Watchlist mentions found since the last note went out (at most three days back; 24 hours when none went out):
    at 15:30 that is everything the morning run found, and nothing shown twice."""
    from . import watchlist
    floor = (dt.datetime.now() - dt.timedelta(days=3)).isoformat(timespec="seconds")
    since = _last_at(root)
    if not since or since < floor:
        since = (dt.datetime.now() - dt.timedelta(hours=24)).isoformat(timespec="seconds")
    return [m for m in watchlist.mentions(root, 4) if m.get("found", "") >= since]


def fold(root: Path, cfg: dict, day: str, draft: dict, new_mentions: list | None = None) -> dict:
    """DRAFT (subject, text, html already filled by takes._fill) with the note's sections after it. The subject stays
    the draft's: replies (D/N/B) are matched on it. -> a message ready to send."""
    if new_mentions is None:
        new_mentions = fresh_mentions(root)
    L, H, _ = _sections(root, cfg, day, new_mentions, with_draft=True)
    rule = '<hr style="border:0;border-top:1px solid #d1d5db;margin:24px 0 8px">'
    head = ('<div style="font-size:17px;font-weight:600;margin:0 0 4px">Your editor\'s note</div>'
            '<p style="margin:0 0 6px;color:#555;font-size:13px">The queue, today\'s suggestions and the watchlist. '
            'Each button opens the queue page with that one change ready.</p>')
    note_html = ('<div style="max-width:660px;margin:0 auto;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
                 'color:#111">' + rule + head + "".join(H) + "</div>")
    note_text = "\n\n" + "=" * 40 + "\nYOUR EDITOR'S NOTE\n" + "\n".join(L).strip() + "\n"
    return {"subject": draft["subject"], "text": draft["text"].rstrip() + _defuse(note_text),
            "html": draft["html"] + _defuse(note_html), "note": True}


def draft_message(root: Path, cfg: dict, target: str, title: str, doc: str = "", review: bool = True,
                  today: str = "") -> dict:
    """The 15:30 email: tomorrow's draft (takes.build_dd_email), with the note folded in unless email.editor_note
    says otherwise. -> {"subject", "text", "html", "note": bool}, ready to send."""
    from . import takes
    m = takes.build_dd_email(root, cfg, target, title, doc=doc, review=review)
    msg = {"subject": m["subject"], "text": takes._fill(m["text"]), "html": takes._fill(m["html"]), "note": False}
    if mode(cfg) == "draft":
        today = today or (dt.date.fromisoformat(target) - dt.timedelta(days=1)).isoformat()
        msg = fold(root, cfg, today, msg)
    return msg


def send_draft(root: Path, cfg: dict, target: str, title: str, doc: str = "", review: bool = True, log=print) -> dict:
    """Send the 15:30 email to Steven and say so in the log. -> {"ok", "subject", "note"}."""
    from .mailer import call, ecfg
    to = ecfg(cfg).get("test_to") or ""
    if not to:
        return {"ok": False, "error": "email.test_to is not set"}
    today = (dt.date.fromisoformat(target) - dt.timedelta(days=1)).isoformat()
    msg = draft_message(root, cfg, target, title, doc=doc, review=review, today=today)
    if msg["note"]:
        _push_queue(root, cfg)
    out = call(cfg, "send", to=to, subject=msg["subject"], text=msg["text"], html=msg["html"])
    ok = bool(out.get("ok"))
    log((f"Draft email sent to the owner: {msg['subject']}" + (" (with the editor's note)" if msg["note"] else ""))
        if ok else f"draft email not sent: {out.get('error') or out}"[:200])
    if msg["note"]:
        mark_sent(root, today, ok, draft=target, doc=doc)
    return {"ok": ok, "subject": msg["subject"], "note": msg["note"]}


def after_draft(root: Path, cfg: dict, day: str, draft: dict, log=print) -> dict:
    """At 15:30, after draft_tomorrow: when its email carried the note, nothing more. When no draft email went out
    (nothing to draft, the weekly cap, a failed draft), the note goes on its own so the queue and watchlist still
    reach Steven, once a day."""
    if mode(cfg) != "draft" or draft.get("note"):
        return {"skipped": "in the draft email" if draft.get("note") else f"editor_note: {mode(cfg)}"}
    if not (cfg.get("email") or {}).get("enabled"):
        return {"skipped": "email is off"}
    r = send(root, cfg, day, new_mentions=fresh_mentions(root))
    log(f"Editor's note (on its own, no draft email today): {r.get('subject') or r.get('skipped') or r.get('error')}")
    return r


def drafted(root: Path, target: str) -> dict | None:
    """TARGET's deep dive when it is drafted (written, not yet voiced)."""
    from . import deepdive
    rec = deepdive.latest(root, target)
    return rec if rec and rec.get("status") == "written" else None


def _doc(root: Path, day: str, target: str) -> str:
    try:
        st = json.loads((root / STAMP).read_text("utf-8"))
        return str(st.get("doc") or "") if st.get("draft") == target else ""
    except (OSError, json.JSONDecodeError):
        return ""


def preview(root: Path, cfg: dict, day: str) -> dict:
    """What 15:30 sends (or sent) for DAY: the draft email with the note when tomorrow is drafted, else the note."""
    target = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
    rec = drafted(root, target) if mode(cfg) == "draft" else None
    if rec:
        return draft_message(root, cfg, target, rec.get("title", ""), doc=_doc(root, day, target), review=True, today=day)
    return build(root, cfg, day) | {"note": False}
