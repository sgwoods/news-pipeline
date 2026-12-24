"""Action-needed email to Steven when the daily edition can't go out (Steven, 2026-10-19: "if there is an error
causing things to not run daily notify me on email if I need to take action and outline what the issue and action
need to be").

One email per issue per day, to the owner address only (email.test_to); the callers also show a Mac notification. Each email
says what happened, what is affected, and what to do: in the chat or on the dashboard first, Terminal last.

Release gate: an alert is the one email that does NOT wait for the gate, because the gate being blocked is the most
common reason for one. That is safe because it can only go to the owner (Code.gs also limits recipients), its text is
built here from fixed templates plus the pipeline's own error messages (defused, no fetched content), and it is
checked by the email privacy gate like any other message. docs/security/RELEASE.md records this exception.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

STATE = "data/state/alerts.json"
REPO = "~/Developer/news-pipeline"

DASH = "http://127.0.0.1:8775/"
# What to do, chat and dashboard first (Steven, 2026-11-03: revisions are driven from the chat, the dashboard and
# notifications, not from commands pasted into Terminal). The Terminal line is a last resort, shown last.
KINDS = {
    "approval": ("Approval needed before the briefing can go out",
                 "Security-sensitive files changed since your last release approval, so the release gate is holding "
                 "back the site, the podcast and the emails.",
                 ['Approve in the prompt on your Mac or phone if one is showing, or press Approve under "Needs you" '
                  'on the dashboard ({dash})',
                  'or tell Claude in the chat "approve the gate": it reviews the changed files and queues the approval',
                  '{then}']),
    "approval-evening": ("Approval needed before tomorrow's briefing",
                         "Security-sensitive files changed since your last release approval, so the release gate is "
                         "holding back the site, the podcast and the emails.",
                         ['Approve in the prompt on your Mac or phone, or press Approve under "Needs you" on the '
                          'dashboard ({dash})', 'or tell Claude in the chat "approve the gate"', '{then}']),
    "gate": ("The release gate failed a check",
             "A release-gate check other than the approval failed (tests, secrets scan, invariants or the output "
             "privacy scan), so nothing is published or emailed.",
             ['Tell Claude in the chat "the release gate failed": it reads the gate report and fixes the cause',
              'it then queues the held send; you confirm in the chat']),
    "run": ("This morning's run did not produce a briefing",
            "The daily run finished without a briefing.",
            ['Tell Claude in the chat "this morning\'s run failed": it reads the run log and queues a retry',
             'or press Run on the dashboard\'s Control page ({dash}control)']),
    "missing": ("Today's edition was not built by 08:00",
                "The 08:00 check found no edition for today: the morning run did not write one, or it is stuck or "
                "gone (details below). If it could be stopped, the edition is being rebuilt now from the items "
                "already fetched (no new fetch), then held for your takes, published and emailed as on any morning.",
                ['Nothing to do if a "Briefing ready" notification follows: the rebuild worked',
                 'otherwise tell Claude in the chat "today\'s edition is missing": it reads the run log and queues '
                 'what is needed',
                 'the run log is on the dashboard\'s Control page ({dash}control)']),
    "late": ("Today's edition is late: a run is still going",
             "The morning check found no edition for today and a run still working (details below). An earlier run "
             "that holds the model is stopped at 05:00 and an overnight run stops itself at "
             "schedule.overnight_deadline, so this means something else is slow or stuck. Nothing was sent twice or lost.",
             ['Tell Claude in the chat "the edition is late": it reads the run log and the Mac\'s state and fixes the cause',
              'the run and its log are on the dashboard\'s Control page ({dash}control)',
              'do not approve or send anything by hand while the run is going: it sends when it finishes']),
    "power": ("The Mac is on battery: tonight's overnight runs will crawl",
              "The overnight run started with the Mac on battery power (details below). On battery macOS sleeps in "
              "short maintenance wakes even with the run holding the Mac awake, so a 25 minute run takes hours "
              "(12-24: 9 hours). The run stops itself at the overnight deadline and the 05:00 run does the rest.",
              ['Plug the Mac in before tomorrow night (it only needs to be on its charger overnight)',
               'or tell Claude in the chat "the Mac was on battery": it checks the night\'s run times']),
    "publish": ("The site and podcast were not published",
                "The briefing was built but the publish step failed.",
                ['Press "Send it now" under "Needs you" on the dashboard ({dash}): it retries the publish and then the email',
                 'or tell Claude in the chat "send today\'s held edition"']),
    "audio": ("A section of today's podcast was not heard by the check",
              "The as-published check transcribed today's episode from the public feed and compared it with its "
              "script; one section was not heard, even on a second pass of its own time window (details below). "
              "This is a machine check: it can miss speech that follows a sound or music, so listen before acting.",
              ['Listen at the timestamp below', 'if it really is missing or garbled, tell Claude "the listen check '
               'failed" in the chat: it can re-voice the day from the same script']),
    "claude": ("Claude Code is not answering: tomorrow's edition would ship without its editor",
               "The evening check asked headless Claude Code (`claude -p`) for one word and got an error (details below). "
               "Until it answers, the run still ships, but with mechanical selection, no editorial, no deep dive.",
               ['On the Mac: open Terminal, run `claude /login`, sign in, then `claude -p "say ok"` to confirm',
                'the Home status board shows a red "Claude CLI" tile until the next run succeeds']),
    "claude-run": ("Today's edition is being written without Claude",
                   "At the start of the run headless Claude Code (`claude -p`) did not answer, and still did not after "
                   "the wait (details below). The run goes on with the local model: mechanical selection, no editorial, "
                   "no deep dive, and no podcast if the script has no story sections.",
                   ['On the Mac: open Terminal, run `claude /login`, sign in, then `claude -p "say ok"` to confirm',
                    'then tell Claude in the chat "remaster today" (or queue `remaster` for the day on the Queue page): '
                    'the episode is rebuilt from the written edition and the podcast published',
                    'the Home status board shows a red "Claude CLI" tile until a run succeeds']),
    "claude-signin": ("Claude Code's sign-in ends soon: renew it before the edition loses its editor",
                      "Claude Code's sign-in on the Mac ends in the next few days (details below). Once it ends, "
                      "`claude -p` stops answering and the edition, podcast and deep dive go out without their editor. "
                      "Renewing doesn't move the date: it needs a new sign-in.",
                      ['On the Mac: open Terminal, run `claude auth login` and sign in in the browser',
                       'then `claude auth status` shows the new end date; the Home status board\'s Claude CLI tile turns '
                       'green on the next check']),
    "network": ("The Mac had no network this morning: today's edition was built from the archive",
                "DNS did not answer when the 05:00 run started, nor at any check up to the wait deadline (details "
                "below), so there was no live fetch: the edition is written from what the overnight runs had already "
                "archived. Nothing about this appears in the edition, the email, the site or the podcast.",
                ['Check the Mac\'s Wi-Fi or network connection (and the router)',
                 'once it is back, nothing else to do: the publish and email retry on the next scheduled run; '
                 'or tell Claude in the chat "rebuild today\'s edition" for a fresh fetch and rebuild',
                 'source health leaves outage runs out, so no source is marked failing because of it']),
    "x": ("X is not being read: no new posts from X today",
          "The X reader did not answer with fresh posts (details below). Until 12-21 it served cached posts and every "
          "account looked fine; now that counts as a failure. The edition goes out without new X posts; other "
          "sources are read as usual.",
          ['Tell Claude in the chat "X is down": it checks the morning list read and the reader, and switches to '
           'the fallback (docs/OPERATIONS.md, "X")',
           'or save a list by hand with the capture bookmarklet; the next run imports it']),
    "x-relay": ("X-Relay could not read any X list",
                "Every list feed failed on every instance in the pool and on the paid backup (details below). The edition goes out with "
                "the X accounts read one at a time where a mirror answers, and without the lists otherwise. One "
                "alert a day; it tries again at the next run.",
                ['Tell Claude in the chat "X-Relay is down": it checks status.d420.de for healthy instances and the '
                 'pool on the Sources page (docs/OPERATIONS.md, "X")',
                 'or save a list by hand with the capture bookmarklet; the next run imports it']),
    "socialdata-low": ("The X paid backup (SocialData) has about a week of balance left",
                       "At the rate the balance has dropped over the last 30 days (details below), it runs out in a "
                       "week or less. The free mirrors still come first; once the balance is gone, a day they are all "
                       "down has no X lists. Repeats every 3 days while under a week.",
                       ["Top up at socialdata.tools (dashboard, Billing); the Sources page on the dashboard ({dash}) "
                        "shows the balance history",
                        'or tell Claude in the chat "SocialData is low" to check why the backup was used so much']),
    "guests": ("The guest sweep could not finish a pass",
               "A part of the daily guest sweep failed (details below): YouTube's bot check after one retry, or a "
               "service that did not answer. That pass is reported as failed, never as 'nothing found'; the edition "
               "goes out with the sources read as usual.",
               ['Tell Claude in the chat "guest sweep failed": it reruns the sweep outside the claude -p windows',
                "or see the sweep's status on the Record page of the dashboard ({dash})"]),
    "x-browser": ("The morning X list read stopped",
                  "The reading Chrome stopped at a guardrail (details below) and read nothing more today. It never "
                  "retries the same day; two stops in 7 days turn it off for a week (data/state/x-browser.json).",
                  ['Tell Claude in the chat "the X list read stopped"; if it left the list page, Claude opens the '
                   'reading Chrome on x.com for you to log in again',
                   'If X showed a warning (unusual activity, rate limit): do nothing on X from that profile, and use '
                   'the manual capture meanwhile (docs/OPERATIONS.md, "X")']),
    "episode": ("No podcast today: the script had no stories to read",
                "The spoken script kept no story section (the sections were lost to model errors, details below), so "
                "the run published the written edition without an episode rather than a 40-second shell.",
                ['Check the Claude CLI tile on the Home status board; if it is red, run `claude /login` on the Mac',
                 'then queue `remaster` for the day on the Queue page (or tell Claude "remaster today"): the episode '
                 'is written from the edition and published as usual']),
    "deepdive": ("No deep dive today",
                 "The edition is out but no deep dive was published for the day (details below). The topic that was "
                 "meant to air is back at the top of Up next for tomorrow.",
                 ['Nothing to do unless the Claude CLI tile is red (then `claude /login` on the Mac)',
                  'or tell Claude in the chat "publish today\'s deep dive" to write and voice it now']),
    "morning": ("The morning rebuild failed; the 05:00 edition stands",
                "The 08:00 check found news that would change the lead and tried to rebuild the edition before the "
                "cutoff, but the rebuild failed. The edition written at 05:00 goes out as planned (details below).",
                ['Tell Claude in the chat "rebuild today\'s edition": it reads the run log and queues fetch, reprocess and rebrief',
                 'or let it go: tomorrow\'s edition carries the story']),
    "accuracy": ("A claim in today's edition may need a correction",
                 "The accuracy audit re-checked some of today's claims against their own sources, and at least one "
                 "came back only partly right or contradicted (details below). It is a machine check: read the claim "
                 "against its source before deciding.",
                 ['Open today\'s edition and the source the details name',
                  'if it is wrong, tell Claude in the chat what to correct: it queues the correction (shown on the '
                  'page and on the Accuracy page)', 'if it is fine, nothing to do']),
    "email": ("The subscriber email did not go out",
              "The briefing was built but sending the email failed.",
              ['Press "Send it now" under "Needs you" on the dashboard ({dash})',
               'or tell Claude in the chat "send today\'s held edition"']),
}
FALLBACK = {"approval": './np release-check approve "reviewed: <what changed>"',
            "approval-evening": './np release-check approve "reviewed: <what changed>"',
            "gate": "./np release-check", "run": "./np daily", "publish": "./np publish", "email": "./np email send"}


def _load(root: Path) -> dict:
    try:
        return json.loads((root / STATE).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def already(root: Path, day: str, kind: str) -> bool:
    return bool(((_load(root).get(day) or {}).get(kind) or {}).get("sent"))


def _mark(root: Path, day: str, kind: str, ok: bool) -> None:
    d = _load(root)
    d = {k: v for k, v in d.items() if k >= (dt.date.fromisoformat(day) - dt.timedelta(days=14)).isoformat()}
    d.setdefault(day, {})[kind] = {"at": dt.datetime.now().isoformat(timespec="seconds"), "sent": ok}
    p = root / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1) + "\n", "utf-8")


def build(kind: str, day: str, detail: str = "", files=(), next_try: str = "", when: str = "morning") -> dict:
    title, what, steps = KINDS[kind]
    then = ("that's all: the approval sends what was held back (site, podcast, email, your note)" if when == "morning"
            else "nothing else: tomorrow's 05:00 run will go out as normal")
    steps = [s.format(repo=REPO, then=then, dash=DASH) for s in steps]
    if when == "evening":
        what = what.replace("is holding back", "will hold back tomorrow morning's")
    lines = [f"{title} ({day})", "", "What happened", what]
    if detail:
        lines += ["", "Details", detail.strip()[:900]]
    if files:
        lines += ["", "Changed files to review", *[f"- {f}" for f in list(files)[:20]],
                  f"(diff: cd {REPO} && git diff <last approved commit> -- <file>)"]
    lines += ["", "What to do", *[f"{i}. {s}" for i, s in enumerate(steps, 1)]]
    if kind in FALLBACK:
        lines += [f"(Only if the chat and dashboard are unavailable, in Terminal: cd {REPO} && {FALLBACK[kind]})"]
    if next_try:
        lines += ["", f"An automatic retry runs at {next_try}; it sends as soon as the problem is fixed."]
    lines += ["", "Sent by the news pipeline on your Mac. One email per issue per day."]
    text = "\n".join(lines)
    import html as h
    body = "".join(f"<p style='margin:0 0 6px'>{h.escape(l)}</p>" if l else "<br>" for l in lines)
    # the mail script only sends subjects that start with "AI Briefing" (Code.gs send action)
    return {"subject": f"AI Briefing · Action needed: {title.lower()} ({day})", "text": text,
            "html": f"<div style='font-family:-apple-system,Helvetica,Arial,sans-serif;font-size:15px'>{body}</div>"}


def send(root: Path, cfg: dict, kind: str, day: str = "", detail: str = "", files=(), next_try: str = "",
         when: str = "morning", log=None) -> bool:
    """Email Steven once per (day, kind). -> True if an email went out now. (The caller shows the Mac notification.)"""
    log = log or print
    day = day or dt.date.today().isoformat()
    from .env import staging
    if staging(root):                                    # a blocked outbound step is expected in staging
        log(f"staging: {kind} alert not sent ({detail[:120]})")
        return False
    if already(root, day, kind):
        return False
    from . import mailer
    msg = build(kind, day, detail, files, next_try, when)
    msg["text"], msg["html"] = mailer.defuse(msg["text"]), mailer.defuse(msg["html"])
    to = (mailer.ecfg(cfg).get("test_to") or "").strip()
    ok = False
    try:
        if not to:
            raise mailer.MailError("email.test_to is not set")
        bad = mailer.privacy_gate({**msg, "to": to}, cfg)
        if bad:
            raise mailer.MailError("privacy gate: " + "; ".join(bad)[:200])
        out = mailer.call(cfg, "send", subject=msg["subject"], html=msg["html"], text=msg["text"], to=to, _alert=True)
        ok = bool(out.get("ok"))
    except Exception as e:  # noqa: BLE001 - the Mac notification below still fires
        log(f"alert email not sent: {e}")
    if ok:                                       # a failed attempt is retried by the next scheduled run
        _mark(root, day, kind, ok)
    try:
        from . import ntfy
        ntfy.notify(cfg, f"AI Briefing · {KINDS[kind][0]}", mailer.defuse(detail[:300]) or KINDS[kind][1][:300],
                    priority=4, tags=("warning",), root=root)
    except Exception:  # noqa: BLE001
        pass
    log(f"alert: {kind} ({'emailed' if ok else 'notification only'})")
    return ok
