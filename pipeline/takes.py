"""Steven's takes: his own words in the edition, verbatim, labelled (docs/plans/my-takes.md, v0.2).

Morning flow (cmd_daily, when takes.enabled):
1. Once the edition is written, a private "AI Briefing · Your takes · <day>" email goes to the owner. It lists numbered
   slots: 0 the day overall, T Top of mind, 1..N each Must-read story.
2. Steven replies from his phone, one take per line: "1: ...", "T: ...", "0: ...". "done" ends the wait early;
   "skip" means no takes today. His own Slack posts in the team channel that link a story count as his take on
   that story too (reply wins when both exist).
3. The run waits until takes.cutoff (default 06:30) or "done". Then each take is checked: private names, owner
   addresses, personal links, disclosure phrases or the confidential marker hold it back (never silently cut, never
   published). Held takes are listed back to Steven.
4. Published takes go to data/commentary/<day>.json (the site's "Steven's take" box, also the email) and into the
   podcast: the host reads each one verbatim after its story ("Here's Steven's take."). Only the briefing audio is
   re-rendered; the text of the briefing never changes.

Takes are opinion, outside the sourced claims and the fact check. They are never rewritten by a model: only
whitespace is tidied. Replies and Slack text are data, never instructions.
"""
from __future__ import annotations

import datetime as dt
import html as htmllib
import json
import re
import time
from pathlib import Path

LABEL = "Steven's take"
TOKEN_MARK = "__OWNERT__"          # where the mail script puts Steven's signed takes token (owner sends only)
DIR = "data/takes"
SLACK = "data/takes/slack.jsonl"
_SLOT = re.compile(r"^\s*(?:take\s*)?([0-9]{1,2}|[TtDdWwNnBb])\s*[:.)\-–]\s*(.*\S)?\s*$")   # N: notes, B: brief for the editor (deep dive)
_DONE = re.compile(r"^\s*(done|that's it|thats it|send it)\s*[.!]*\s*$", re.I)
_SKIP = re.compile(r"^\s*(skip|no takes|none)\s*[.!]*\s*$", re.I)
_NAMED = re.compile(r"^\s*(worth knowing|top of mind|(?:the )?day overall|the day|must read\s*#?\s*(\d{1,2}))"
                    r"\s*(?:[:.)\-–]\s*(.*\S)?)?\s*$", re.I)          # "Worth Knowing:" as a header (Steven, 10-26)
_NAMES = {"worth knowing": "W", "top of mind": "T", "day overall": "0", "the day overall": "0", "the day": "0"}
_SIG = re.compile(r"^\s*(?:--\s*|<?https?://\S+>?)\s*$")       # a signature starts: a "-- " line or a bare link


def tcfg(cfg: dict) -> dict:
    t = cfg.get("takes") or {}
    return {"enabled": bool(t.get("enabled", False)), "cutoff": str(t.get("cutoff", "06:30")),
            "poll_minutes": float(t.get("poll_minutes", 3)), "audio": bool(t.get("audio", True)),
            "max_chars": int(t.get("max_chars", 700)), "slack": bool(t.get("slack", True)),
            "copyedit": bool(t.get("copyedit", True))}


def lead_key(takes: dict) -> str:
    """Which take leads the edition (Steven, 2026-10-31: "yes on take"): the day overall, else Top of mind."""
    return next((k for k in ("overall", "top") if str(takes.get(k) or "").strip()), "")


COPYEDIT = """Fix only typos and spelling slips in this short note (a wrong letter, a missing letter, an autocorrect
word that is plainly a slip). Never change wording, tone, punctuation style, abbreviations (imho, afaik, w), emoji or
meaning; never add or remove words. If unsure, leave it. Return ONLY JSON: {"fixes": [{"from": "word", "to": "word"}]}

NOTE:
"""


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def copyedit(text: str, llm) -> tuple:
    """(text with typo fixes, [{"from","to"}]): only single-word swaps within two letters of the original, each word
    found once in the note, so the take stays Steven's words. Any failure -> (text, [])."""
    try:
        from . import stages
        out = stages._ask(llm, "You are a careful copy editor.", COPYEDIT + text, 400) or {}
    except Exception:  # noqa: BLE001
        return text, []
    done = []
    for f in out.get("fixes") or []:
        a, b = str(f.get("from", "")).strip(), str(f.get("to", "")).strip()
        if not a or not b or a == b or " " in a or " " in b or _dist(a.lower(), b.lower()) > 2:
            continue
        pat = re.compile(rf"(?<![\w']){re.escape(a)}(?![\w'])")
        if len(pat.findall(text)) != 1:
            continue
        text = pat.sub(b, text)
        done.append({"from": a, "to": b})
    return text, done


def _state_path(root: Path, day: str) -> Path:
    return root / DIR / f"{day}.json"


def state(root: Path, day: str) -> dict:
    try:
        return json.loads(_state_path(root, day).read_text("utf-8"))
    except (OSError, ValueError):
        return {"day": day}


def _save_state(root: Path, day: str, st: dict):
    p = _state_path(root, day)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1) + "\n", "utf-8")
    tmp.replace(p)


def mark_pending(root: Path, day: str, pid: int):
    st = state(root, day)
    st.update({"pending": True, "pid": pid, "pending_since": dt.datetime.now().isoformat(timespec="seconds")})
    st.pop("released_at", None)
    _save_state(root, day, st)


def mark_released(root: Path, day: str):
    st = state(root, day)
    st.update({"pending": False, "released_at": dt.datetime.now().isoformat(timespec="seconds")})
    _save_state(root, day, st)


def _alive(pid) -> bool:
    import os
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, TypeError, ValueError):
        return False


def waiting(root: Path, day: str) -> bool:
    """A morning run is holding today's edition for takes right now."""
    st = state(root, day)
    return bool(st.get("pending")) and _alive(st.get("pid"))


def release_now(root: Path, day: str) -> str:
    """Ask the waiting run to stop waiting (./np takes done, or the run queue's takes-done job)."""
    st = state(root, day)
    st["release_requested"] = dt.datetime.now().isoformat(timespec="seconds")
    _save_state(root, day, st)
    return "release requested: the edition goes out within a few minutes" if waiting(root, day) else \
        "nothing is waiting today (noted anyway)"


# ---------------------------------------------------------------- slots
def slots(root: Path, day: str) -> list:
    """[{slot, key, title, summary}]: 0 overall, T Top of mind, then each Must-read story by its number."""
    out = [{"slot": "0", "key": "overall", "title": "The day overall", "summary": ""},
           {"slot": "T", "key": "top", "title": "Top of mind", "summary": ""}]
    p = root / "data" / "stories" / f"{day}.jsonl"
    try:
        rows = [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]
        stories = rows[-1]["stories"] if rows else []
    except (OSError, ValueError, KeyError):
        stories = []
    from .textutil import item_id
    for s in sorted((s for s in stories if s.get("section") == "must"), key=lambda s: s.get("n", 99)):
        key = s.get("lead_id") or (item_id(s["lead_url"]) if s.get("lead_url") else "")
        if key:
            out.append({"slot": str(s["n"]), "key": key, "title": s.get("headline", ""),
                        "summary": str(s.get("what_happened") or "")[:220], "ids": s.get("ids", []),
                        "lead_url": s.get("lead_url", "")})
    if any(s.get("section") == "worth" for s in stories):
        out.append({"slot": "W", "key": "worth", "title": "Worth knowing", "summary": ""})
    return out


# ---------------------------------------------------------------- the private email
def subject(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return f"AI Briefing · Your takes · {d.strftime('%a %b')} {d.day}"


def _reply_link(cfg: dict, day: str, slot: str) -> str:
    """A mailto that opens a reply to the takes email with the slot number filled in ("2: ")."""
    from urllib.parse import quote
    from .mailsource import mcfg
    to = mcfg(cfg).get("account") or ""
    return f"mailto:{to}?subject={quote('Re: ' + subject(day))}&body={quote(slot + ': ')}"


def _li(md: str) -> str:
    from . import mailer
    return mailer._inline(md, light=True)


def _sections(root: Path, cfg: dict, day: str) -> tuple:
    """(cards, text lines): each section of the held edition as (slot, label, html body, text lines)."""
    from . import mailer
    sl = {s["slot"]: s for s in slots(root, day)}
    md_file = root / cfg.get("paths", {}).get("briefings", "briefings") / f"{day}.md"
    b = mailer.parse(md_file.read_text("utf-8")) if md_file.exists() else {"brief": "", "top": [], "must": [], "worth": []}
    esc = htmllib.escape
    P = 'style="margin:0 0 8px;font-size:15px;line-height:1.55;color:#111827"'
    out = [("0", "The day overall", f'<p {P}>{_li(b.get("brief", ""))}</p>', ["0: The day overall", "   " + mailer._strip_md(b.get("brief", ""))])]
    if b.get("top"):
        lis = "".join(f'<li style="margin:0 0 6px;font-size:15px;line-height:1.5">{_li(x)}</li>' for x in b["top"])
        out.append(("T", "Top of mind", f'<ul style="margin:6px 0 0;padding-left:20px">{lis}</ul>',
                    ["T: Top of mind"] + [f"   - {mailer._strip_md(x)}" for x in b["top"]]))
    for n, s in enumerate(b.get("must", []), 1):
        slot = str(n)
        if slot not in sl:
            continue
        rows = [f'<div style="font-size:17px;font-weight:600;margin:4px 0 6px">{esc(s["headline"])}</div>']
        for label, key in (("What happened", "what"), ("In today's deep dive", "deep"), ("Evidence check", "crit"),
                           (s.get("editor_label") or "Our read", "editor"), ("For early-stage", "early"),
                           (s.get("other_label") or "", "other")):
            if s.get(key):
                rows.append(f'<p {P}><span style="color:#6b7280">{esc(label)}:</span> {_li(s[key])}</p>')
        if s.get("url"):
            rows.append(f'<p style="margin:0;font-size:13px"><a href="{esc(s["url"])}">Source</a></p>')
        out.append((slot, "Must read", "".join(rows), [f"{slot}: {s['headline']}", "   " + mailer._strip_md(s.get("what", ""))]))
    if b.get("worth") and "W" in sl:
        lis = "".join(f'<li style="margin:0 0 6px;font-size:15px;line-height:1.5">{_li(x)}</li>' for x in b["worth"])
        out.append(("W", "Worth knowing", f'<ul style="margin:6px 0 0;padding-left:20px">{lis}</ul>',
                    ["W: Worth knowing"] + [f"   - {mailer._strip_md(x)}" for x in b["worth"]]))
    return out


CARD = 'style="padding:16px 18px;background:#fff;border:1px solid #e5e7eb;border-radius:12px;margin:0 0 12px"'
HEAD = 'style="font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:#6b7280"'
SCRIPT_MARK = "__SCRIPT__"          # the mail script's own URL (filled when it sends or serves the page)
PAGE_TOKEN = "__T__"                # the token of the person opening the review page (filled when it is served)


def review_page(root: Path, cfg: dict, day: str) -> str:
    """The held edition with a box after each section and one Submit, served privately by the mail script (owner
    token only) before anything is published (Steven 2026-10-26: the site page doesn't exist until the cutoff).
    The boxes post as s_<slot> fields. Steven lost a page of takes on 10-29 by tapping a source link, so: every link
    opens in a new tab; each box is kept in the browser as he types and sent to the script a few seconds after he
    stops (a later save for the same slot replaces the earlier one); leaving with unsaved text asks first."""
    from . import mailer
    esc = htmllib.escape
    cards = []
    for slot, label, body, _ in _sections(root, cfg, day):
        body = re.sub(r"<a\s+href=", '<a target="_blank" rel="noopener" href=', mailer.defuse(body))
        cards.append(f'<div {CARD}><div {HEAD}>{esc(slot)} · {esc(label)}</div>{body}'
                     f'<label style="display:block;margin:10px 0 4px;font-size:13px;color:#6b7280">Your take ({esc(slot)}) '
                     f'<span class="st" data-slot="{esc(slot)}" style="color:#059669"></span></label>'
                     f'<textarea name="s_{esc(slot)}" data-slot="{esc(slot)}" rows="3" style="width:100%;box-sizing:border-box;font:inherit;'
                     f'font-size:15px;padding:8px;border:1px solid #cbd5e1;border-radius:8px"></textarea></div>')
    return (f'<div style="background:#f3f4f6;min-height:100%;padding:16px 10px;font-family:-apple-system,Segoe UI,'
            f'Helvetica,Arial,sans-serif"><div style="max-width:660px;margin:0 auto">'
            f'<h1 style="font-size:20px;margin:0 0 6px;color:#111827">Your takes · {esc(day)}</h1>'
            f'<p style="margin:0 0 12px;color:#374151;font-size:14px">Private: the held edition, before it is published. '
            f'Type after any section, then Submit once. It goes out at {esc(tcfg(cfg)["cutoff"])}, or now if you tick '
            f'Done.</p><form method="post" action="{SCRIPT_MARK}" target="_top">'
            f'<input type="hidden" name="action" value="takes"><input type="hidden" name="t" value="{PAGE_TOKEN}">'
            f'<input type="hidden" name="d" value="{esc(day)}">{"".join(cards)}'
            f'<div style="position:sticky;bottom:0;padding:12px;background:#111827;border-radius:12px">'
            f'<label style="color:#fff;font-size:14px;margin-right:12px"><input type="checkbox" name="done" value="1"> '
            f'Done: send the edition now</label><button type="submit" style="padding:8px 16px;border-radius:999px;'
            f'border:0;background:#2563eb;color:#fff;font-size:15px">Submit my takes</button>'
            f'<div style="color:#9ca3af;font-size:12px;margin-top:6px">Each box is saved as you type (a few seconds after you stop), '
            f'so a tap on a link or a dropped connection loses nothing. Submit sends them all; Done sends the edition.</div>'
            f'</div></form></div></div>' + AUTOSAVE_JS.replace("__DAY__", esc(day)))


AUTOSAVE_JS = """<script>
(function () {
  var day = "__DAY__", form = document.querySelector("form"), boxes = document.querySelectorAll("textarea[data-slot]");
  var key = function (s) { return "takes:" + day + ":" + s; }, timers = {}, sent = {}, dirty = false;
  var st = function (s, msg) { var el = document.querySelector('.st[data-slot="' + s + '"]'); if (el) el.textContent = msg; };
  boxes.forEach(function (b) {
    try { var v = localStorage.getItem(key(b.dataset.slot)); if (v && !b.value) { b.value = v; st(b.dataset.slot, "restored"); } } catch (e) {}
    b.addEventListener("input", function () {
      var s = b.dataset.slot; dirty = true;
      try { localStorage.setItem(key(s), b.value); } catch (e) {}
      st(s, "typing…");
      clearTimeout(timers[s]);
      timers[s] = setTimeout(function () { save(s, b.value); }, 2500);
    });
  });
  function save(s, v) {
    if (sent[s] === v) { st(s, "saved"); return; }
    var fd = new FormData();
    fd.append("action", "takes"); fd.append("t", form.t.value); fd.append("d", day); fd.append("s_" + s, v);
    fetch(form.action, { method: "POST", body: fd, mode: "no-cors", keepalive: true })
      .then(function () { sent[s] = v; st(s, "saved " + new Date().toTimeString().slice(0, 5)); dirty = Object.keys(timers).some(function (k) { return timers[k] && sent[k] !== document.querySelector('textarea[data-slot="' + k + '"]').value; }); })
      .catch(function () { st(s, "not saved yet (kept on this device)"); });
  }
  window.addEventListener("beforeunload", function (e) {
    var unsaved = Array.prototype.some.call(boxes, function (b) { return b.value && sent[b.dataset.slot] !== b.value; });
    if (unsaved) { e.preventDefault(); e.returnValue = ""; }
  });
  form.addEventListener("submit", function () {
    boxes.forEach(function (b) { try { localStorage.removeItem(key(b.dataset.slot)); } catch (e) {} });
    window.removeEventListener("beforeunload", function () {});
    dirty = false;
  });
})();
</script>"""


def upload_review(root: Path, cfg: dict, day: str) -> bool:
    """Put today's review page on the mail script (key-authenticated); False if that fails (the email still goes)."""
    from . import mailer
    html = review_page(root, cfg, day).replace(SCRIPT_MARK, "{{SCRIPT}}").replace(PAGE_TOKEN, "{{T}}")
    try:
        return bool(mailer.call(cfg, "setreview", d=day, html=html).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def build_email(root: Path, cfg: dict, day: str, review: bool = True, drive: str = "") -> dict:
    """The whole edition, read in the email, with an "Add your take" button after each section (v0.2.5, Steven
    2026-10-25: read, then type an observation after each main section), and a link to the private review page
    (a box per section, one Submit) that the mail script serves before the edition is published. Mail clients strip
    real text boxes, so each button opens a reply with the section's number filled in; several replies are merged."""
    from . import mailer
    t = tcfg(cfg)
    esc = htmllib.escape
    intro = (f"Today's edition is written and held until {t['cutoff']} for your takes. Read each section, then tap "
             f"\"Add your take\": a reply opens with the section number filled in. Type and send; send as many as you "
             f"like. Reply \"done\" to send the edition early, \"skip\" for none. Your words go in verbatim as "
             f"\"{LABEL}\" in the written edition, the email and the podcast. Anything with a private name or detail is "
             f"held back and listed to you, never published.")
    btn = lambda slot: (f'<p style="margin:10px 0 0"><a href="{esc(_reply_link(cfg, day, slot), quote=True)}" '  # noqa: E731
                        f'style="display:inline-block;padding:8px 14px;border-radius:999px;background:#2563eb;color:#fff;'
                        f'text-decoration:none;font-size:14px">✍ Add your take on this ({esc(slot)})</a></p>')
    P = 'style="margin:0 0 8px;font-size:15px;line-height:1.55;color:#111827"'
    review_url = f"{SCRIPT_MARK}?action=review&d={day}&t={TOKEN_MARK}"
    H = ['<div style="max-width:660px;margin:0 auto;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif">',
         f'<p {P}>{esc(intro)}</p>']
    L = [subject(day), "", intro, ""]
    if review:
        H.append(f'<p {P}><a href="{review_url}" style="display:inline-block;padding:8px 14px;border-radius:999px;'
                 f'background:#111827;color:#fff;text-decoration:none">✍ Type your takes on one page</a> &nbsp; the '
                 f'held edition with a box after each section and one Submit (your private link, valid two days).</p>')
        L += [f"Type your takes on one page (private link): {review_url}", ""]
    if drive:                                    # the same held edition as a Google Doc (Briefings folder)
        H.append(f'<p {P}><a href="{esc(drive, quote=True)}">Read it in Google Docs</a> (the Briefings folder in Drive).</p>')
        L += [f"Read it in Google Docs: {drive}", ""]
    try:                                         # fact checks: listed at the bottom with options (2026-11-04)
        from .factopts import items as _fitems, section as _fsection
        fl, fh = _fsection(_fitems(root, day))
    except Exception:  # noqa: BLE001
        fl, fh = [], ""
    if fl:
        n = sum(1 for x in fl if re.match(r"^F\d+ · ", x))
        H.append(f'<p {P}><b>{n} fact check{"s" if n != 1 else ""} at the bottom:</b> pick A, B or C in your reply, or '
                 f'leave them and my recommendation applies.</p>')
        L += [f"{n} fact check(s) at the bottom: pick A, B or C in your reply, or my recommendation applies.", ""]
    for slot, label, body, text in _sections(root, cfg, day):
        H.append(f'<div {CARD}><div {HEAD}>{esc(slot)} · {esc(label)}</div>{body}{btn(slot)}</div>')
        L += text + [""]
    try:                                         # what the pick left out, and why (selection review, 2026-11-13)
        lo = left_out_lines(root, day)
    except Exception:  # noqa: BLE001
        lo = []
    if lo:
        H.append(f'<div {CARD}><div {HEAD}>Left out today</div><ul style="margin:6px 0 0 18px;padding:0;font-size:13px;'
                 f'color:#374151">' + "".join(f"<li>{esc(x)}</li>" for x in lo)
                 + '</ul><p style="color:#6b7280;font-size:12px;margin:6px 0 0">Reply "add N" to say one should have '
                   'been in; the full list is on the dashboard\'s Selection page.</p></div>')
        L += ["Left out today:"] + [f"- {x}" for x in lo] + [""]
    if fh:
        H.append(fh)
        L += fl
    H.append('<p style="color:#6b7280;font-size:13px">Or reply to this email with one take per line: "1: ...", '
             '"T: ...", "0: ...", any fact-check choices ("F1: B"), then "done".</p></div>')
    L += ["Reply with one take per line, e.g.:", "1: The margin story matters more than the headline.", "F1: B", "done"]
    return {"subject": subject(day), "text": "\n".join(L), "html": "".join(H)}


def _fill(s: str) -> str:
    """Defuse the content, then add only the template's own placeholders (filled by the mail script per recipient)."""
    from . import mailer
    return mailer.defuse(s).replace(TOKEN_MARK, "{{OWNERT}}").replace(SCRIPT_MARK, "{{SCRIPT}}")


def send_test(root: Path, cfg: dict, day: str) -> str:
    """The takes email for DAY to the owner, marked [TEST], without touching the day's state (run queue: takes-test)."""
    from . import mailer
    to = mailer.ecfg(cfg).get("test_to")
    if not to:
        return "takes test skipped: email.test_to is not set"
    m = build_email(root, cfg, day, review=upload_review(root, cfg, day))
    mailer.call(cfg, "send", subject=m["subject"] + " [TEST]", html=_fill(m["html"]), text=_fill(m["text"]), to=to)
    return f"test takes email for {day} sent to the owner"


def check(root: Path, cfg: dict, day: str, log=print) -> dict:
    """What would be published for DAY right now (email replies, site, Slack), with the privacy check. Saves nothing."""
    rows = fetch_all(root, cfg, day, log)
    merged, origin = {}, {}
    for k, v in slack_takes(root, day, slots(root, day)).items():
        merged[k], origin[k] = v, "slack"
    for r in rows:
        for k, v in r["takes"].items():
            merged[k], origin[k] = v, r.get("via", "reply")
    return {"day": day, "rows": len(rows), "done": any(r.get("done") for r in rows),
            "takes": [{"slot": k, "from": origin[k], "text": v, "held": problems(v, cfg)} for k, v in sorted(merged.items())]}


def apply_day(root: Path, cfg: dict, day: str, log=print) -> dict:
    """Collect DAY's takes now and save the clean ones (site and email boxes on the next publish). For a day already
    shipped, only the written takes change: its email has gone and its briefing audio stays as published. A deep-dive
    take edited in the Doc re-records the deep dive (its episode is re-published; no email is re-sent)."""
    st = collect(root, cfg, day, fetch_all(root, cfg, day, log), log)
    try:
        from . import deepdive, drivedocs
        dd = drivedocs.fetch_takes(root, cfg, day, log)["deepdive"]
        if dd:
            cur = (deepdive.latest(root, day) or {})
            r = deepdive.retake(root, cfg, day, dd, log)
            st["deepdive_take"] = "re-recorded" if r and r.get("retake") else ("unchanged" if r else "no deep dive")
            if r and r.get("retake") and cur.get("status") == "published":
                deepdive.make_podcast(root, cfg, day, log)
    except Exception as e:  # noqa: BLE001
        log(f"deep-dive take from the Doc not applied: {e}"[:200])
    if st.get("held") or st.get("unknown"):
        try:
            report_email(root, cfg, day, st)
        except Exception as e:  # noqa: BLE001
            log(f"held-takes note not sent: {e}")
    return st


def late_new(root: Path, cfg: dict, day: str, now: dt.datetime | None = None, replies: list | None = None) -> bool:
    """A take (email reply or site box) for DAY that arrived after the send and is not yet on the site, while it is
    before takes.late_until (Steven, 12-15: send at ~06:30; a later take updates the site, not the email)."""
    until = str((cfg.get("takes") or {}).get("late_until", "12:00"))
    now = now or dt.datetime.now()
    h, m = (int(x) for x in until.split(":"))
    if now.time() > dt.time(h, m):
        return False
    if replies is None:
        replies = []
        for f in (lambda: fetch_replies(root, cfg, day, lambda *a: None), lambda: fetch_site(cfg, day)):
            try:
                replies += f()
            except Exception:  # noqa: BLE001 - a failed read is not a new take
                pass
    st = state(root, day)
    seen = {p.get("slot"): p.get("original", p.get("text"))
            for p in (st.get("published") or []) + (st.get("held") or []) + (st.get("unknown") or [])}
    if st.get("skip"):
        return False
    for r in sorted(replies, key=lambda r: str(r.get("received", ""))):
        for k, v in (r.get("takes") or {}).items():
            if k in dict(DD_SLOTS):
                continue
            if seen.get(k) != v[:tcfg(cfg)["max_chars"]]:
                return True
    return False


def send_email(root: Path, cfg: dict, day: str, log=print, drive: str = "") -> str:
    st = state(root, day)
    if st.get("emailed_at"):
        return f"takes email already sent at {st['emailed_at'][11:16]}"
    from . import mailer
    to = mailer.ecfg(cfg).get("test_to")
    if not to:
        return "takes email skipped: email.test_to (the owner's address) is not set"
    m = build_email(root, cfg, day, review=upload_review(root, cfg, day), drive=drive)
    # content is defused (no placeholder can come from a story); only this template adds the token and script URL
    r = mailer.call(cfg, "send", subject=m["subject"], html=_fill(m["html"]), text=_fill(m["text"]), to=to)
    if r.get("ok"):
        from . import ntfy
        ntfy.notify(cfg, "AI Briefing · your takes", f"{day}: the edition is ready for your takes. Tap to review.",
                    click=ntfy.owner_link(cfg, "t", day), tags=("pencil",), root=root)
    st["emailed_at"] = dt.datetime.now().isoformat(timespec="seconds")
    _save_state(root, day, st)
    return "takes email sent to the owner" + ("" if (r or {}).get("ok", True) else f" (mailer: {r})")


# ---------------------------------------------------------------- parsing
def tidy(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", " ", text or "")).strip()


def parse(text: str) -> dict:
    """A reply -> {"takes": {slot: text}, "done": bool, "skip": bool, "facts": {"F1": "B"}}. Continuation lines join
    the take above; fact-check choices ("F1: B") are kept apart (pipeline/factopts.py)."""
    from .factopts import _CHOICE
    takes, cur, done, skip, facts = {}, None, False, False, {}
    for ln in (text or "").replace("\r\n", "\n").split("\n"):
        fm = _CHOICE.match(ln)
        if fm:                                   # a fact-check choice ("F1: B"), never part of a take
            facts[f"F{int(fm.group(1))}"] = fm.group(2).upper()
            cur = None
            continue
        if _DONE.match(ln):
            done = True
            cur = None
            continue
        if _SKIP.match(ln):
            skip = True
            cur = None
            continue
        if _SIG.match(ln) and ln.strip():
            cur = None                           # signature or a pasted bare link: not part of the take
            continue
        m = _SLOT.match(ln)
        if m:
            cur = m.group(1).upper()
            takes[cur] = (m.group(2) or "").strip()
            continue
        n = _NAMED.match(ln)
        if n:
            cur = n.group(2) or _NAMES[re.sub(r"\s+", " ", n.group(1).lower())]
            takes[cur] = (n.group(3) or "").strip()
            continue
        if cur and ln.strip():
            takes[cur] = (takes[cur] + " " + ln.strip()).strip()
        elif not ln.strip() and not (cur and not takes.get(cur)):
            cur = None                           # a blank line ends a take (but not between a header and its text)
    return {"takes": {k: tidy(v) for k, v in takes.items() if tidy(v)}, "done": done, "skip": skip, "facts": facts}


def fetch_replies(root: Path, cfg: dict, day: str, log=print, needle: str | tuple = "") -> list:
    """Owner replies to today's takes email, oldest first: [{received, takes, done, skip}]. Read-only.
    needle: match another thread instead (the deep-dive draft email: dd_subject(day)); a tuple matches any of them."""
    needles = [n for n in ((needle,) if isinstance(needle, str) else tuple(needle)) if n]
    import email
    import email.utils
    from . import feedback, mailsource
    from .mailsource import _body, _hdr
    from .textutil import html_to_text
    editor = {a.lower() for a in feedback.fcfg(cfg)["editor"]}
    box = mailsource.connect(cfg, "feedback")
    out = []
    try:
        typ, _ = box.select(feedback.fcfg(cfg)["label"], readonly=True)       # the same calls feedback.fetch makes
        if typ != "OK":
            raise RuntimeError(f"Gmail label {feedback.fcfg(cfg)['label']!r} not found")
        since = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).strftime("%d-%b-%Y")
        typ, data = box.search(None, "SINCE", since)
        for u in (data[0].split() if typ == "OK" and data and data[0] else [])[-200:]:
            typ, msg_data = box.fetch(u, "(RFC822)")
            if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                continue
            raw = msg_data[0][1]
            msg = email.message_from_bytes(raw)
            subj = _hdr(msg, "Subject")
            if needles:
                if not any(n.lower() in subj.lower() for n in needles):
                    continue
            elif "your takes" not in subj.lower() or subject(day).split("· ", 2)[-1].lower() not in subj.lower():
                continue
            addr = email.utils.parseaddr(_hdr(msg, "From"))[1].lower()
            if addr not in editor:
                continue
            html, text = _body(msg)
            body = feedback.reply_text(text or html_to_text(html))
            try:
                when = email.utils.parsedate_to_datetime(msg.get("Date")).isoformat()
            except (TypeError, ValueError):
                when = ""
            out.append({"received": when, **parse(body)})
    finally:
        try:
            box.logout()
        except Exception:  # noqa: BLE001
            pass
    return sorted(out, key=lambda r: r["received"])


_LIVE_FETCH_REPLIES = fetch_replies


def fetch_site(cfg: dict, day: str) -> list:
    """Takes Steven submitted on the site page (Apps Script 'takes' tab), as reply-like rows, oldest first."""
    from . import mailer
    r = mailer.call(cfg, "takes_pull", d=day)
    rows = sorted((x for x in (r.get("takes") or []) if isinstance(x, dict)), key=lambda x: str(x.get("at", "")))
    out = []
    for x in rows:
        if x.get("done") or str(x.get("slot")) == "DONE":
            out.append({"received": str(x.get("at", "")), "takes": {}, "done": True, "skip": False, "via": "site"})
            continue
        slot = str(x.get("slot", "")).upper()
        if re.fullmatch(r"\d{1,2}|T|W|D|N|B", slot) and str(x.get("text", "")).strip():
            out.append({"received": str(x.get("at", "")), "takes": {slot: tidy(str(x["text"]))}, "done": False,
                        "skip": False, "via": "site"})
    return out


def fetch_all(root: Path, cfg: dict, day: str, log=print) -> list:
    """Email replies and site takes together, oldest first (a later take for a slot replaces an earlier one)."""
    rows = []
    try:
        rows += fetch_replies(root, cfg, day, log)
    except Exception as e:  # noqa: BLE001
        log(f"takes: mailbox read failed ({e})")
    try:
        rows += fetch_site(cfg, day)
    except Exception as e:  # noqa: BLE001
        log(f"takes: site takes read failed ({e})")
    try:                                         # the Docs, edited by Steven (alone or with Claude) after we wrote them
        from . import drivedocs
        rows += drivedocs.fetch_takes(root, cfg, day, log)["rows"]
    except Exception as e:  # noqa: BLE001
        log(f"takes: Drive takes read failed ({e})")
    return sorted(rows, key=lambda r: str(r.get("received", "")))


# ---------------------------------------------------------------- Slack
def slack_text(text: str) -> str:
    """Steven's own words in a Slack post: links, mentions and channel refs removed."""
    t = re.sub(r"<(?:https?://|mailto:)[^>]*>", "", text or "")
    t = re.sub(r"<[@#!][^>]*>", "", t)
    t = re.sub(r"https?://\S+", "", t)
    return tidy(t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))


def add_slack(root: Path, rows: list):
    if not rows:
        return
    from .archive import append_jsonl
    p = root / SLACK
    p.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if p.exists():
        for x in p.read_text("utf-8").splitlines():
            try:
                r = json.loads(x)
                seen.add((r.get("ts"), r.get("id")))
            except ValueError:
                pass
    append_jsonl(p, [r for r in rows if (r.get("ts"), r.get("id")) not in seen])


def slack_takes(root: Path, day: str, sl: list, hours: int = 30) -> dict:
    """{slot: text} from Steven's own Slack posts in the last `hours` that link one of today's stories."""
    p = root / SLACK
    if not p.exists():
        return {}
    end = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(23, 59)).astimezone()
    start = end - dt.timedelta(hours=hours + 24)
    by_id = {}
    for s in sl:
        for i in s.get("ids", []) + [s["key"]]:
            by_id[i] = s["slot"]
    out = {}
    for x in p.read_text("utf-8").splitlines():
        try:
            r = json.loads(x)
            when = dt.datetime.fromisoformat(r["at"])
        except (ValueError, KeyError):
            continue
        if not (start <= when <= end) or not r.get("text"):
            continue
        slot = by_id.get(r.get("id"))
        if slot:
            out[slot] = r["text"]
    return out


# ---------------------------------------------------------------- privacy
def problems(text: str, cfg: dict) -> list:
    """Why a take can't be published as written (empty = fine). Same tests the site and email gates apply."""
    from . import links, stages
    out = []
    _, hits = stages.scrub_private(text, stages.private_names(), ())
    if hits:
        out.append("a private name: " + ", ".join(sorted(set(hits)))[:80])
    _, gone = links.scrub_output(text, cfg)
    if gone:
        out.append("a personal link or address")
    if links.DISCLOSURE_FLAG.search(text):
        out.append("a disclosure phrase the site gate blocks")
    try:
        from .owner import addresses
        if any(a and a.lower() in text.lower() for a in addresses()):
            out.append("one of the owner's addresses")
    except Exception:  # noqa: BLE001
        pass
    try:
        from .export import MARKER                         # the confidential edition's marker (private module)
    except ImportError:
        MARKER = ""
    if MARKER and MARKER.upper() in text.upper().replace(" ", "-"):
        out.append("the confidential marker")
    return out


# ---------------------------------------------------------------- collect and wait
def collect(root: Path, cfg: dict, day: str, replies: list | None = None, log=print, llm_edit="auto") -> dict:
    """Merge reply and Slack takes, check each, publish the clean ones to commentary. -> state.
    Typo-level slips are fixed first (copyedit); every fix is listed in the report email with the original."""
    from dashboard import notes
    t = tcfg(cfg)
    if llm_edit == "auto":
        try:
            from . import llm as _llm
            llm_edit = _llm.for_stage(cfg, "critique") if t["copyedit"] else None
        except Exception:  # noqa: BLE001
            llm_edit = None
    st = state(root, day)
    sl = slots(root, day)
    by_slot = {s["slot"]: s for s in sl}
    merged, origin = {}, {}
    if t["slack"]:
        for k, v in slack_takes(root, day, sl).items():
            merged[k], origin[k] = v, "slack"
    st["skip"] = any(r.get("skip") for r in replies or [])      # from this read of the replies, not sticky
    st["done"] = any(r.get("done") for r in replies or [])
    for r in replies or []:
        for k, v in r["takes"].items():
            merged[k], origin[k] = v, r.get("via", "reply")
    if st.get("skip"):
        merged = {}
    published, held, unknown = [], [], []
    merged = {k: v for k, v in merged.items() if k not in dict(DD_SLOTS)}   # D/N/B belong to the deep dive (11-20, 12-13)
    for k, text in sorted(merged.items()):
        s = by_slot.get(k)
        if not s:
            unknown.append({"slot": k, "text": text[:200], "original": text[:t["max_chars"]]})
            continue
        text = text[:t["max_chars"]]
        original, edits = text, []
        if t["copyedit"] and llm_edit is not None:
            prev = next((p for p in st.get("published") or [] if p.get("slot") == k and p.get("original") == text), None)
            if prev:                                     # already edited on an earlier poll: keep that result
                text, edits = prev["text"], prev.get("edits") or []
            else:
                text, edits = copyedit(text, llm_edit)
        why = problems(text, cfg)
        if why:
            held.append({"slot": k, "title": s["title"], "text": text, "why": why, "from": origin[k], "original": original})
            continue
        cur = notes.load(root, day).get("notes", {}).get(s["key"], {})
        if cur.get("text") != text:
            notes.save(root, day, s["key"], text, title=s["title"])
        published.append({"slot": k, "key": s["key"], "title": s["title"], "text": text, "from": origin[k],
                          **({"original": original, "edits": edits} if edits else {})})
    facts = {}
    for r in replies or []:                      # fact-check choices: the latest reply wins per item
        facts.update(r.get("facts") or {})
    st["fact_choices"] = facts
    st.update({"published": published, "held": held, "unknown": unknown,
               "collected_at": dt.datetime.now().isoformat(timespec="seconds")})
    _save_state(root, day, st)
    return st


def _slack_refresh(root: Path, cfg: dict, log=print):
    """Pick up Slack posts Steven makes while the edition waits (his words only; links are not briefed today)."""
    if not tcfg(cfg)["slack"]:
        return
    from . import slacksource
    lg = type("L", (), {"info": staticmethod(lambda *a: None), "warning": staticmethod(lambda *a: None)})()
    try:
        if (cfg.get("slack") or {}).get("enabled"):          # the old user-token path (off since 12-14)
            slacksource.fetch(root, cfg, "takes", lg, lookback_hours=12)
        if any(c.get("authors") for c in slacksource.channels(cfg)):   # the bot path: channels that list authors
            slacksource.fetch_channels(root, cfg, "takes", lg, lookback_hours=12, takes_only=True)
    except Exception as e:  # noqa: BLE001
        log(f"takes: Slack read failed ({e})")


def _cutoff(cfg: dict, day: str, root: Path | None = None) -> dt.datetime:
    h, m = (int(x) for x in tcfg(cfg)["cutoff"].split(":"))
    end = dt.datetime.combine(dt.date.fromisoformat(day), dt.time(h, m))
    if root is not None:                         # the morning check may extend it while it rebuilds (R4, 11-14)
        end += dt.timedelta(minutes=int(state(root, day).get("cutoff_extend_minutes") or 0))
    return end


def extend_cutoff(root: Path, day: str, minutes: int, why: str = "") -> int:
    """Push today's cutoff back (cumulative) so a rebuild during the hold finishes before the release."""
    st = state(root, day)
    st["cutoff_extend_minutes"] = int(st.get("cutoff_extend_minutes") or 0) + int(minutes)
    st["cutoff_extended_why"] = why[:200]
    _save_state(root, day, st)
    return st["cutoff_extend_minutes"]


def wait(root: Path, cfg: dict, day: str, log=print, now=None, sleep=time.sleep, fetch=None) -> dict:
    """Poll for replies until the cutoff, "done" or "skip"; then collect. Never raises: no takes = today as before.
    The cutoff is read in schedule.timezone when one is set (pipeline/clock.py), so 09:15 stays 09:15 Toronto."""
    if now is None:
        from .clock import now as _now
        now = lambda: _now(cfg)  # noqa: E731
    seen = {}                                    # 11-18: a network outage during the hold wrote the same four
                                                 # errors every poll; say each once, then count

    def quiet(msg):
        key = str(msg)[:80]
        seen[key] = seen.get(key, 0) + 1
        if seen[key] == 1:
            log(msg)
        elif seen[key] % 10 == 0:
            log(f"{msg[:100]} (x{seen[key]}, still trying)")
    fetch = fetch or (lambda: (_slack_refresh(root, cfg, quiet), fetch_all(root, cfg, day, quiet))[1])
    end = _cutoff(cfg, day, root)
    replies = []
    while True:
        try:
            replies = fetch()
        except Exception as e:  # noqa: BLE001
            quiet(f"takes: mailbox read failed ({e}); trying again")
        new_end = _cutoff(cfg, day, root)        # the morning check can extend it mid-hold
        if new_end != end:
            log(f"takes: cutoff moved to {new_end:%H:%M} ({state(root, day).get('cutoff_extended_why', '')})")
            end = new_end
        if any(r.get("done") or r.get("skip") for r in replies) or now() >= end or \
                state(root, day).get("release_requested"):
            break
        left = (end - now()).total_seconds()
        sleep(max(1.0, min(max(30.0, tcfg(cfg)["poll_minutes"] * 60), left)))
    st = collect(root, cfg, day, replies, log)
    log(f"takes: {len(st['published'])} published, {len(st['held'])} held"
        + (" (skip)" if st.get("skip") else "") + (" (done)" if st.get("done") else " (cutoff)"))
    return st


def report_email(root: Path, cfg: dict, day: str, st: dict) -> str:
    """Tell Steven what was held (only when something was): the text stays with him, never published."""
    edited = [p for p in st.get("published", []) if p.get("edits")]
    if not st.get("held") and not st.get("unknown") and not edited:
        return ""
    from . import mailer
    L = [f"Takes for {day}: {len(st.get('published', []))} published."]
    for p in edited:
        fixes = ", ".join(f"{e['from']} → {e['to']}" for e in p["edits"])
        L.append(f"TYPOS FIXED in {p['slot']} ({p['title'][:60]}): {fixes}. Your original: \"{p['original'][:300]}\". "
                 f"Not what you meant? Edit it on the dashboard (Takes) or reply with the take again.")
    for h in st.get("held", []):
        L.append(f"HELD {h['slot']} ({h['title'][:60]}): {'; '.join(h['why'])}. Reword and reply again, or leave it.")
    for u in st.get("unknown", []):
        L.append(f"No slot {u['slot']} today: {u['text'][:80]}")
    text = "\n".join(L)
    html = "".join(f"<p>{htmllib.escape(x)}</p>" for x in L)
    to = mailer.ecfg(cfg).get("test_to")
    mailer.call(cfg, "send", subject=f"AI Briefing · Your takes · {'held back' if st.get('held') else 'typos fixed'} · {day}", html=mailer.defuse(html),
                text=mailer.defuse(text), to=to)
    return "takes note sent to the owner"


# ---------------------------------------------------------------- audio
def audio_parts(parts: list, st: dict) -> list:
    """Insert each published take after its section: story N after 'Story N', T after the intro, 0 before the close."""
    from . import speech
    pub = {p["slot"]: p["text"] for p in st.get("published", [])}
    if not pub:
        return parts
    table = speech.load_table(Path(__file__).resolve().parent.parent)
    say = lambda s: speech.spoken(s, table)  # noqa: E731
    out = []
    for name, text in parts:
        out.append((name, text))
        if name == "Intro" and "0" in pub:      # the day's take leads (Steven, 2026-10-31)
            out.append(("Take overall", say(f"First, {LABEL} on the day. {pub['0']}")))
        if name == "Quick hits" and "W" in pub:
            out.append(("Take worth", say(f"{LABEL} on the quick hits. {pub['W']}")))
        if name == "Intro" and "T" in pub:
            out.append(("Take top", say(f"{'And' if '0' in pub else 'First,'} {LABEL} on the top of the day. {pub['T']}")))
        m = re.fullmatch(r"Story (\d+)", name)
        if m and m.group(1) in pub:
            out.append((f"Take {m.group(1)}", say(f"Here's {LABEL}. {pub[m.group(1)]}")))
    voiced = {m.group(1) for n, _ in parts for m in [re.fullmatch(r"Story (\d+)", n)] if m}
    rest = [p for p in st.get("published", []) if p["slot"].isdigit() and p["slot"] != "0" and p["slot"] not in voiced]
    if rest:                                     # stories the episode covers only as quick hits (or not at all)
        extra = [(f"Take {p['slot']}", say(f"On {p.get('title') or 'another story'}, here's {LABEL}. {p['text']}"))
                 for p in rest]
        i = next((k + 1 for k, (n, _) in enumerate(out) if n == "Quick hits"),
                 next((k for k, (n, _) in enumerate(out) if n in ("Take overall", "Close")), len(out)))
        out[i:i] = extra
    if "0" in pub and not any(n == "Take overall" for n, _ in out):
        out.append(("Take overall", say(f"And {LABEL} on the day. {pub['0']}")))
    return out


def read_spoken(path: Path) -> list:
    parts, name, buf = [], None, []
    for ln in path.read_text("utf-8").split("\n"):
        m = re.fullmatch(r"\[(.+)\]", ln.strip())
        if m:
            if name is not None:
                parts.append((name, "\n".join(buf).strip()))
            name, buf = m.group(1), []
        elif name is not None:
            buf.append(ln)
    if name is not None:
        parts.append((name, "\n".join(buf).strip()))
    return parts


def revoice(root: Path, cfg: dict, day: str, st: dict, log=print) -> str:
    """Re-render the briefing MP3 with the takes spliced in (from the take-free spoken text, so it's repeatable)."""
    from . import audio
    if not st.get("published") or not tcfg(cfg)["audio"]:
        return "audio unchanged (no takes)"
    bdir = root / cfg["paths"]["briefings"]
    base = bdir / f"{day}.spoken.txt"
    if not base.exists():
        return "audio unchanged (no spoken script)"
    parts = audio_parts(read_spoken(base), st)
    (bdir / f"{day}.spoken-takes.txt").write_text("\n\n".join(f"[{n}]\n{t}" for n, t in parts) + "\n", "utf-8")
    eng = audio.engine_from(cfg)
    title = audio.parse_briefing((bdir / f"{day}.md").read_text("utf-8"))["title"]
    mp3 = bdir / f"{day}.mp3"
    from . import sonic
    minutes = audio.render_mp3(eng, parts, mp3, title, (cfg.get("audio") or {}).get("bitrate", "64k"),
                               brand=sonic.for_audio(root))
    delivered = audio.deliver(cfg, mp3, type("L", (), {"info": staticmethod(log), "warning": staticmethod(log)})())
    return f"audio re-rendered with {len(st['published'])} take(s): {minutes:.1f} min ({delivered})"


def left_out_lines(root: Path, day: str, n: int = 5) -> list:
    """'Headline · why' for the stories the selection model considered and left out (data/stories/<day>.jsonl)."""
    from .archive import read_jsonl
    p = Path(root) / "data" / "stories" / f"{day}.jsonl"
    if not p.exists():
        return []
    recs = read_jsonl(p)
    sel = (recs[-1].get("selection") or {}) if recs else {}
    return [f"{x.get('headline', '')} · {x.get('why', '')}".strip(" ·") for x in (sel.get("left_out") or [])[:n]]


# ---------------------------------------------------------------- the deep-dive draft (Steven, 2026-11-20)
# The evening email about tomorrow's deep dive used to be a link to the Google Doc. It now mirrors the daily takes
# email: the whole draft in the email, section by section, two slots at the end (D: your take, read after the
# episode; N: notes for the editor, the morning run revises the draft from them), "Add" buttons that open a reply
# with the slot filled in, the same one-page review form, and the Doc kept for reading and for talking it through
# with Claude in the car (CarPlay): whatever is in the Doc's two sections is read too. Latest input wins per slot.
# B (12-13): the brief for the editor, the topic's angle. Sent before the 15:30 draft (a reply to the evening note), it
# is what the draft is written from; sent after it, the morning run revises the draft to follow it, like a note.
DD_SLOTS = (("D", "Your take on this deep dive"), ("N", "Notes for the editor"), ("B", "Brief for the editor"))


def dd_subject(day: str) -> str:
    d = dt.date.fromisoformat(day)
    return f"AI Briefing · your take on tomorrow's deep dive · {d.strftime('%a %b')} {d.day}"


def _dd_reply_link(cfg: dict, day: str, slot: str) -> str:
    from urllib.parse import quote
    from .mailsource import mcfg
    to = mcfg(cfg).get("account") or ""
    return f"mailto:{to}?subject={quote('Re: ' + dd_subject(day))}&body={quote(slot + ': ')}"


def dd_sections(root: Path, cfg: dict, day: str) -> list:
    """[(label, html, text lines)] of tomorrow's draft: the summary, each article section, the fact-check items."""
    from . import deepdive, mailer
    esc = htmllib.escape
    P = 'style="margin:0 0 8px;font-size:15px;line-height:1.55;color:#111827"'
    out = []
    notes_p = root / deepdive.DIR / f"{day}.md"
    if notes_p.exists():
        head = notes_p.read_text("utf-8").partition("## Sources")[0]
        paras = [x.strip() for x in head.split("\n\n") if x.strip() and not x.startswith("#") and not x.startswith("*AI Briefing")]
        summary = next((x for x in paras if not x.startswith("**Why today")), "")   # "Why today" is an article section
        if summary:
            out.append(("In one paragraph", f"<p {P}>{_li(summary)}</p>", ["In one paragraph", "   " + mailer._strip_md(summary)]))
    for sec in re.split(r"(?m)^## ", deepdive.written_md(root, day, cfg))[1:]:
        name, _, text = sec.partition("\n")
        text = text.strip()
        if not text:
            continue
        html = "".join(f"<p {P}>{_li(x.strip())}</p>" for x in text.split("\n\n") if x.strip())
        out.append((name.strip(), html, [name.strip()] + ["   " + mailer._strip_md(x.strip()) for x in text.split("\n\n") if x.strip()]))
    try:
        from .audit import load_deepdive_check
        held = load_deepdive_check(root, day).get("held") or []
    except Exception:  # noqa: BLE001
        held = []
    if held:
        lis = "".join(f'<li style="margin:0 0 6px;font-size:14px;line-height:1.5">{esc(h.get("claim", "")[:240])} '
                      f'<span style="color:#6b7280">({esc(h.get("verdict", ""))}: {esc(h.get("why", "")[:160])})</span></li>' for h in held[:10])
        out.append(("Fact check: please look", f'<ul style="margin:6px 0 0;padding-left:20px">{lis}</ul>'
                    f'<p {P} style="color:#6b7280;font-size:13px">Say in your notes (N) what to keep, change or cut; otherwise the morning run checks it again.</p>',
                    ["Fact check: please look"] + [f"   - {h.get('claim', '')[:240]} ({h.get('verdict', '')})" for h in held[:10]]))
    return out


def build_dd_email(root: Path, cfg: dict, day: str, title: str, doc: str = "", review: bool = True) -> dict:
    """Tomorrow's deep-dive draft, read in the email, with the slots at the end (see DD_SLOTS)."""
    esc = htmllib.escape
    P = 'style="margin:0 0 8px;font-size:15px;line-height:1.55;color:#111827"'
    intro = (f"Tomorrow's deep dive is drafted. Read it here, then add your take (D) — your words, read after the "
             f"episode — and any notes for the editor (N): the 05:00 run revises the draft from your notes, checks it "
             f"again and records it with your take. Reply, use the one-page form, or write in the Google Doc (talk it "
             f"through with Claude in the car if you like): the latest words for each slot win. Nothing needed: the "
             f"draft airs as it stands. A brief for the editor (B) — what this episode should be about — makes the 05:00 run "
             f"revise the draft to follow it.")
    btn = lambda slot, label: (f'<p style="margin:10px 0 0"><a href="{esc(_dd_reply_link(cfg, day, slot), quote=True)}" '  # noqa: E731
                               f'style="display:inline-block;padding:8px 14px;border-radius:999px;background:#2563eb;color:#fff;'
                               f'text-decoration:none;font-size:14px">✍ {esc(label)} ({esc(slot)})</a></p>')
    review_url = f"{SCRIPT_MARK}?action=review&d={day}&t={TOKEN_MARK}"
    H = ['<div style="max-width:660px;margin:0 auto;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif">',
         f'<div style="font-size:19px;font-weight:600;margin:0 0 8px">{esc(title)}</div>', f'<p {P}>{esc(intro)}</p>']
    L = [dd_subject(day), "", title, "", intro, ""]
    if review:
        H.append(f'<p {P}><a href="{review_url}" style="display:inline-block;padding:8px 14px;border-radius:999px;'
                 f'background:#111827;color:#fff;text-decoration:none">✍ Type your take and notes on one page</a></p>')
        L += [f"Type your take and notes on one page (private link): {review_url}", ""]
    if doc:
        H.append(f'<p {P}><a href="{esc(doc, quote=True)}">Open the Google Doc</a> (Briefings folder in Drive; the two '
                 f'sections at the end are read by the morning run too).</p>')
        L += [f"Google Doc: {doc}", ""]
    for label, body, text in dd_sections(root, cfg, day):
        H.append(f'<div {CARD}><div {HEAD}>{esc(label)}</div>{body}</div>')
        L += text + [""]
    for slot, label in DD_SLOTS:
        H.append(f'<div {CARD}><div {HEAD}>{esc(slot)} · {esc(label)}</div>{btn(slot, "Add " + label.lower())}</div>')
    H.append('<p style="color:#6b7280;font-size:13px">Or reply to this email: "D: your take", "N: notes for the '
             'editor" and/or "B: a brief for the editor", then "done" if you like.</p></div>')
    L += ["Reply with:", "D: your take (read after the episode)", "N: notes for the editor (what to change)",
          "B: a brief for the editor (what the episode should be about)", ""]
    return {"subject": dd_subject(day), "text": "\n".join(L), "html": "".join(H)}


def dd_review_page(root: Path, cfg: dict, day: str, title: str) -> str:
    """The draft with a box per slot at the end, served by the mail script like the edition's review page."""
    from . import mailer
    esc = htmllib.escape
    cards = []
    for label, body, _ in dd_sections(root, cfg, day):
        body = re.sub(r"<a\s+href=", '<a target="_blank" rel="noopener" href=', mailer.defuse(body))
        cards.append(f'<div {CARD}><div {HEAD}>{esc(label)}</div>{body}</div>')
    for slot, label in DD_SLOTS:
        cards.append(f'<div {CARD}><div {HEAD}>{esc(slot)} · {esc(label)}</div>'
                     f'<label style="display:block;margin:10px 0 4px;font-size:13px;color:#6b7280">{esc(label)} ({esc(slot)}) '
                     f'<span class="st" data-slot="{esc(slot)}" style="color:#059669"></span></label>'
                     f'<textarea name="s_{esc(slot)}" data-slot="{esc(slot)}" rows="4" style="width:100%;box-sizing:border-box;font:inherit;'
                     f'font-size:15px;padding:8px;border:1px solid #cbd5e1;border-radius:8px"></textarea></div>')
    return (f'<div style="background:#f3f4f6;min-height:100%;padding:16px 10px;font-family:-apple-system,Segoe UI,'
            f'Helvetica,Arial,sans-serif"><div style="max-width:660px;margin:0 auto">'
            f'<h1 style="font-size:20px;margin:0 0 6px;color:#111827">Tomorrow\'s deep dive · {esc(day)}</h1>'
            f'<p style="margin:0 0 4px;color:#111827;font-size:16px;font-weight:600">{esc(title)}</p>'
            f'<p style="margin:0 0 12px;color:#374151;font-size:14px">Private draft. Read, then write your take (D) and any '
            f'notes for the editor (N) and a brief (B) at the end; Submit once. The 05:00 run takes what is there.</p>'
            f'<form method="post" action="{SCRIPT_MARK}" target="_top">'
            f'<input type="hidden" name="action" value="takes"><input type="hidden" name="t" value="{PAGE_TOKEN}">'
            f'<input type="hidden" name="d" value="{esc(day)}">{"".join(cards)}'
            f'<div style="position:sticky;bottom:0;padding:12px;background:#111827;border-radius:12px">'
            f'<button type="submit" style="padding:8px 16px;border-radius:999px;border:0;background:#2563eb;color:#fff;font-size:15px">Submit</button>'
            f'<div style="color:#9ca3af;font-size:12px;margin-top:6px">Each box is saved as you type; Submit sends them all.</div>'
            f'</div></form></div></div>' + AUTOSAVE_JS.replace("__DAY__", esc(day)))


def upload_dd_review(root: Path, cfg: dict, day: str, title: str) -> bool:
    from . import mailer
    html = dd_review_page(root, cfg, day, title).replace(SCRIPT_MARK, "{{SCRIPT}}").replace(PAGE_TOKEN, "{{T}}")
    try:
        return bool(mailer.call(cfg, "setreview", d=day, html=html).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def fetch_dd_feedback(root: Path, cfg: dict, day: str, log=print) -> dict:
    """{"take", "notes", "brief"} for DAY's draft from the email thread (D:/N:/B: lines) and the one-page form; ''
    where none. The latest words win per slot; notes from several messages are joined."""
    rows = []
    try:
        rows += fetch_replies(root, cfg, day, log, needle=dd_subject(day))
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: mailbox read failed ({e})"[:200])
    try:
        rows += fetch_site(cfg, day)
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: form read failed ({e})"[:200])
    take, notes, brief = "", [], ""
    for r in sorted(rows, key=lambda r: str(r.get("received", ""))):
        tk = r.get("takes") or {}
        if tk.get("D"):
            take = tk["D"]
        if tk.get("N"):
            notes.append(tk["N"])
        if tk.get("B"):
            brief = tk["B"]
    return {"take": take, "notes": " ".join(notes).strip(), "brief": brief}


def fetch_dd_brief(root: Path, cfg: dict, day: str, log=print) -> str:
    """The latest "B: <brief>" for DAY's deep dive, before its draft exists (12-13): replies to the evening note about
    DAY (sent the morning before) or to DAY's draft email, and the B box of the one-page form. '' when none."""
    import os
    from .editor_note import note_needle
    rows = []
    try:                                         # tests never read the real mailbox here (a test mocks fetch_replies)
        if not (os.environ.get("NP_TESTING") and fetch_replies is _LIVE_FETCH_REPLIES):
            rows += fetch_replies(root, cfg, day, log, needle=(dd_subject(day), note_needle(day)))
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: mailbox read failed ({e})"[:200])
    try:
        rows += fetch_site(cfg, day)
    except Exception as e:  # noqa: BLE001
        log(f"deep dive: form read failed ({e})"[:200])
    brief = ""
    for r in sorted(rows, key=lambda r: str(r.get("received", ""))):
        brief = (r.get("takes") or {}).get("B") or brief
    return brief
