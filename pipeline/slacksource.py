"""Links Steven shares in an internal Slack channel, as a source (read-only, Slack Web API, free).

The channel is internal, the briefing is not. So only the LINKS travel: each article Steven posted becomes
an item (tier "follow closely", flag SHARED) whose text is the article's own preview (Slack's unfurl), and
whose source note tells the model the article is the source. Nothing anyone else writes in Slack (their
messages, thread replies, the channel's name) is stored as text or reaches any output. Steven's own words on a
link he shares are kept as a take candidate (data/takes/slack.jsonl, decided 2026-10-22): they reach the edition
only as "Steven's take" on that story, after the takes privacy check (pipeline/takes.py), never as source text.
With `links_from: anyone` (Steven, 2026-10-22) links posted by any member count too, as the same kind of
item, credited to the linked source; who posted them is never stored (names in his network stay private).

Setup (docs/SLACK.md): accept the Slack Connect invite with you+briefing@example.com, create a Slack app
in that free workspace with user scopes channels:history, groups:history, channels:read, groups:read, install
it, put the User OAuth Token (xoxp-...) in .env as SLACK_USER_TOKEN, then ./np slack test.

config.yaml slack: {enabled, channel: channel-b, authors: [U...] or emails, lookback_hours: 48}
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
from pathlib import Path

from .textutil import UTC, clean_url, iso, item_id

API = "https://slack.com/api"
# Links that are private by nature never leave Slack: documents, drives, internal tools, other Slack links.
PRIVATE_HOSTS = ("docs.google.com", "drive.google.com", "sheets.google.com", "slides.google.com", "notion.so",
                 "notion.site", "dropbox.com", "app.box.com", "sharepoint.com", "onedrive.live.com", "1drv.ms", "figma.com",
                 "miro.com", "airtable.com", "calendar.google.com", "meet.google.com", "zoom.us", "teams.microsoft.com",
                 "slack.com", "atlassian.net", "loom.com", "docsend.com", "app.pitch.com")


def _private_hosts() -> tuple:
    from .owner import get as owner
    return PRIVATE_HOSTS + tuple(owner()["org_domains"])


def private_link(url: str) -> bool:
    from urllib.parse import urlparse
    h = urlparse(url).netloc.lower()
    return any(h == p or h.endswith("." + p) for p in _private_hosts())
_URL = re.compile(r"<(https?://[^>|]+)(?:\|[^>]*)?>")


class SlackError(RuntimeError):
    pass


def scfg(cfg: dict) -> dict:
    return {"enabled": False, "channel": "", "authors": [], "links_from": "authors", "lookback_hours": 48,
            **(cfg.get("slack") or {})}


def token() -> str:
    from .vault import get
    return get("SLACK_USER_TOKEN").strip()


def _call(client, method: str, **params) -> dict:
    tok = token()
    if not tok:
        raise SlackError("SLACK_USER_TOKEN is not set in .env (see docs/SLACK.md)")
    r = client.get(f"{API}/{method}", params=params, headers={"Authorization": f"Bearer {tok}"})
    r.raise_for_status()
    d = r.json()
    if not d.get("ok"):
        raise SlackError(f"{method}: {d.get('error', 'not ok')}")
    return d


# Slack error codes, said as the reason (12-14: "not visible" hid a workspace whose trial had ended since 11-12).
REASONS = {
    "not_in_channel": "the bot is not a member of the channel: /invite @AI Briefing in it",
    "channel_not_found": "no channel with that id is visible to this token (wrong id, or a Slack Connect channel this "
                         "workspace no longer shares)",
    "missing_scope": "the app lacks a scope (channels:history / groups:history); add it and reinstall the app",
    "invalid_auth": "the token is not valid any more (app uninstalled, or the workspace was deactivated)",
    "account_inactive": "the token's account or workspace is inactive (e.g. a trial workspace that ended)",
    "token_revoked": "the token was revoked; create a new one",
    "not_authed": "no token was sent",
    "team_access_not_granted": "the workspace has not granted this app access to the channel",
}


def reason(error: str) -> str:
    return f"{error}: {REASONS[error]}" if error in REASONS else str(error)


def bot_call(client, method: str, **params) -> dict:
    """_call with the AI Briefing bot's token (the bot path)."""
    from .slackpost import token as bot_token
    tok = bot_token()
    if not tok:
        raise SlackError("SLACK_BOT_TOKEN is not set (./np secrets; slack-setup job)")
    d = client.get(f"{API}/{method}", params=params, headers={"Authorization": f"Bearer {tok}"}).json()
    if not d.get("ok"):
        raise SlackError(f"{method}: {d.get('error', 'not ok')}")
    return d


def channel_by_id(client, channel_id: str, call=None) -> dict:
    """conversations.info on the id: the channel, or a SlackError that says why it can't be read."""
    call = call or _call
    try:
        return call(client, "conversations.info", channel=channel_id)["channel"]
    except SlackError as e:
        code = str(e).split(": ", 1)[-1]
        raise SlackError(f"channel {channel_id}: {reason(code)}") from None


def find_channel(client, name: str, channel_id: str = "") -> dict:
    if channel_id:
        return channel_by_id(client, channel_id)
    name = name.lstrip("#").lower()
    cursor = None
    while True:
        d = _call(client, "conversations.list", types="public_channel,private_channel", limit=200,
                  exclude_archived="true", **({"cursor": cursor} if cursor else {}))
        for ch in d.get("channels", []):
            if ch.get("name", "").lower() == name:
                return ch
        cursor = (d.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            try:                                 # say why: is the token itself still good?
                _call(client, "auth.test")
            except SlackError as e:
                raise SlackError(f"channel #{name} not readable: {reason(str(e).split(': ', 1)[-1])}") from None
            raise SlackError(f"channel #{name} is not among the channels this account can see (left, renamed, or "
                             f"no longer shared with this workspace); set slack.channel_id to get the exact reason")


def author_ids(client, authors: list) -> set:
    """Slack user IDs (U...) as given, or looked up from email addresses (needs users:read.email)."""
    out = set()
    for a in authors or []:
        a = str(a).strip()
        if a.startswith(("U", "W")) and "@" not in a:
            out.add(a)
        elif "@" in a:
            try:
                out.add(_call(client, "users.lookupByEmail", email=a)["user"]["id"])
            except SlackError:
                pass
    return out


def _links(msg: dict) -> list:
    """(url, title, preview) for each link in a message, from Slack's unfurls first, then the text."""
    seen, out = set(), []
    for att in msg.get("attachments") or []:
        u = html.unescape(att.get("original_url") or att.get("title_link") or att.get("from_url") or "")
        if u.startswith("http") and "slack.com" not in u and clean_url(u) not in seen:
            seen.add(clean_url(u))
            out.append((clean_url(u), att.get("title") or "", att.get("text") or att.get("fallback") or "",
                        att.get("service_name") or ""))
    for u in _URL.findall(msg.get("text") or ""):
        cu = clean_url(html.unescape(u))           # Slack escapes & as &amp; in text (12-14: X links twice)
        if cu not in seen and "slack.com" not in cu:
            seen.add(cu)
            out.append((cu, "", "", ""))
    return out


def fetch(root: Path, cfg: dict, run_id: str, log, lookback_hours: int | None = None, client=None) -> dict:
    s = scfg(cfg)
    now = dt.datetime.now(UTC)
    since = now - dt.timedelta(hours=lookback_hours or s["lookback_hours"])
    own = client is None
    if own:
        import httpx
        client = httpx.Client(timeout=20)
    items, per = [], []
    try:
        ch = find_channel(client, s["channel"], s.get("channel_id", ""))
        who = author_ids(client, s["authors"])
        if not who:
            raise SlackError("slack.authors is empty or could not be resolved: only Steven's own posts are read")
        d = _call(client, "conversations.history", channel=ch["id"], oldest=f"{since.timestamp():.6f}", limit=200)
        anyone = s.get("links_from") == "anyone"
        msgs = [m for m in d.get("messages", []) if (m.get("user") in who or (anyone and m.get("user")))
                and m.get("subtype") in (None, "thread_broadcast", "file_share") and not m.get("bot_id")]
        take_rows = []
        for m in msgs:
            when = dt.datetime.fromtimestamp(float(m.get("ts", "0")), UTC)
            mine = m.get("user") in who
            if mine and s.get("takes", True):          # his own words on the link he shares = his take (takes.py)
                from .takes import slack_text
                words = slack_text(m.get("text", ""))
                if len(words.split()) >= 3:
                    for url, _t, _p, _s in _links(m):
                        if not private_link(url):
                            take_rows.append({"ts": m.get("ts"), "at": when.astimezone().isoformat(timespec="seconds"),
                                              "id": item_id(url), "url": url, "text": words[:1500]})
            for url, title, preview, site in _links(m):
                if private_link(url):                 # a deck or doc shared with the team stays in Slack
                    continue
                text = " ".join(x for x in (title, preview) if x).strip()
                items.append({
                    "id": item_id(url), "url": url, "title": title or url, "author": site or "",
                    "published": iso(when), "text": text, "text_chars": len(text),
                    "person": "Shared by Steven" if mine else "Shared internally",
                    "tier": "follow closely", "flags": ["SHARED"], "scrutiny": False,
                    "source_kind": "shared", "source_url": "slack", "source_label": "",
                    "source_note": ("Steven shared this link with his team as worth reading. " if mine else
                                    "Someone on Steven's team shared this link as worth reading. ") +
                                   "The article itself is the source: cite its publisher, never this note, never who "
                                   "shared it, and never mention where it was shared.",
                    "fetched_at": iso(now), "run_id": run_id})
        if take_rows and root is not None:          # no root (a test, a dry read): nothing is written
            from .takes import add_slack
            add_slack(root, take_rows)
            log.info("  your words on %d shared link(s) kept as take candidates", len(take_rows))
        from . import linkedin                       # his own LinkedIn posts are his words, not news
        own_posts = [it for it in items if linkedin.is_own_post(it, cfg)]
        if own_posts and root is not None:
            n = linkedin.add_posts(root, [linkedin.from_item(it) for it in own_posts])
            items = [it for it in items if it not in own_posts]
            log.info("  own LinkedIn post(s): %d -> public record (%d new), not briefed", len(own_posts), n)
        per.append({"person": "Links Steven shared", "kind": "shared", "url": "slack", "status": "ok",
                    "new": len(items), "messages": len(msgs)})
        log.info("  OK   shared links: %d link(s) in %d post(s)", len(items), len(msgs))
    except Exception as e:  # noqa: BLE001
        per.append({"person": "Links Steven shared", "kind": "shared", "url": "slack", "status": "error",
                    "error": f"{type(e).__name__}: {e}"[:300]})
        log.warning("  FAIL shared links (Slack): %s", e)
    finally:
        if own:
            client.close()
    return {"items": items, "sources": per}


# ---------------------------------------------------------------- more channels, read by the bot (2026-10-31)
PULLS = "data/state/slack-pulls.jsonl"


def channels(cfg: dict) -> list:
    """slack.channels: channels whose links are ingested, read with the AI Briefing bot's token (the bot is
    invited to the channel; scope channels:history). Each: {channel, channel_id, enabled, authors?, archive?}.
    `archive: true` (12-14) keeps every post in data/slack/<channel>/ for historical reviews (archive_posts). `authors`
    (Slack user ids, 12-14): their links are "Shared by Steven" (tier follow closely) and their own words on a link
    are take candidates, as the user-token path did; everyone else's stay plain shared links."""
    return [c for c in ((cfg.get("slack") or {}).get("channels") or []) if c.get("enabled", True) and c.get("channel_id")]


def _cue(text: str) -> str:
    """The poster's message, cut down to a private cue for why the link may matter: no mentions, no links, short."""
    t = re.sub(r"<[@#!][^>]*>", "", text or "")
    t = re.sub(r"<https?://[^>]+>|https?://\S+", "", t)
    return " ".join(t.split())[:280]


THREADS_MAX = 12                  # thread reads per channel per pull (conversations.replies), busiest first
CUES_MAX = 3                      # reply cues kept per link


def interest_level(sharers: int, reactions: int, replies: int) -> str:
    """How much the channel engaged with a link (Steven, 12-22: "use their comments as an indicator of interest")."""
    if sharers >= 2 or replies >= 5 or reactions >= 5:
        return "high"
    if replies or reactions:
        return "some"
    return "none"


def interest_line(i: dict) -> str:
    """The private ranking line for an item. Counts only: no names, no words."""
    if not i:
        return ""
    return (f"{i.get('sharers', 1)} member(s) shared it, {i.get('reactions', 0)} reaction(s), {i.get('replies', 0)} "
            f"thread repl(ies): {i.get('level', 'none')} interest")


def _reactions(m: dict) -> int:
    return sum(int(r.get("count") or 0) for r in (m.get("reactions") or []))


def _thread_cues(client, tok: str, channel_id: str, ts: str) -> list:
    """Replies in a link's thread, cut to private cues (mentions and links stripped). [] on any error."""
    try:
        d = client.get(f"{API}/conversations.replies", headers={"Authorization": f"Bearer {tok}"},
                       params={"channel": channel_id, "ts": ts, "limit": 50}).json()
    except Exception:  # noqa: BLE001 - a thread that can't be read never stops the pull
        return []
    if not d.get("ok"):
        return []
    out = []
    for r in d.get("messages") or []:
        if r.get("ts") == ts or r.get("bot_id") or not r.get("user"):
            continue
        c = _cue(r.get("text", ""))
        if len(c.split()) >= 3:
            out.append(c[:160])
    return out


SLACK_ARCHIVE = "data/slack"      # data/slack/<channel>/<YYYY-MM>.jsonl: private (repo data/, never exported)


def _archive_row(m: dict, who: set) -> dict:
    """One post, kept for historical reviews (Steven, 12-14). No poster id or name: "steven" or "member"; mentions
    become "@someone". Private by location: data/ is committed only to the private backup repo."""
    text = re.sub(r"<@[^>]*>", "@someone", m.get("text") or "")
    when = dt.datetime.fromtimestamp(float(m.get("ts", "0")), UTC)
    return {"ts": m.get("ts"), "posted_at": when.astimezone().isoformat(timespec="seconds"),
            "by": "steven" if m.get("user") in who else "member", "text": text,
            "links": [u for u, *_ in _links(m)], **({"replies": m["reply_count"]} if m.get("reply_count") else {})}


def archive_posts(root: Path, channel: str, msgs: list, who: set) -> int:
    """Append posts not yet kept (by ts) to data/slack/<channel>/<month>.jsonl. -> how many were new."""
    import json
    d = root / SLACK_ARCHIVE / channel.lstrip("#")
    d.mkdir(parents=True, exist_ok=True)
    by_month: dict = {}
    for m in msgs:
        if not m.get("ts") or not m.get("user") or m.get("bot_id"):
            continue
        r = _archive_row(m, who)
        by_month.setdefault(r["posted_at"][:7], []).append(r)
    new = 0
    for month, rows in by_month.items():
        p = d / f"{month}.jsonl"
        seen = set()
        if p.exists():
            for line in p.read_text("utf-8").splitlines():
                try:
                    seen.add(json.loads(line).get("ts"))
                except ValueError:
                    pass
        fresh = sorted((r for r in rows if r["ts"] not in seen), key=lambda r: float(r["ts"]))
        if fresh:
            with p.open("a", encoding="utf-8") as f:
                for r in fresh:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            new += len(fresh)
    return new


def archive_history(root: Path, cfg: dict, name: str, days: int | None = None, client=None, log=print) -> int:
    """Backfill: every post the bot can read in a configured channel (paginated), or the last DAYS."""
    from .slackpost import token as bot_token
    c = next((c for c in channels(cfg) if c.get("channel", "").lstrip("#") == name.lstrip("#")), None)
    if not c:
        raise SlackError(f"#{name} is not in slack.channels (with a channel_id)")
    tok = bot_token()
    own = client is None
    if own:
        import httpx
        client = httpx.Client(timeout=30)
    total, cursor = 0, None
    try:
        params = {"channel": c["channel_id"], "limit": 200}
        if days:
            params["oldest"] = f"{(dt.datetime.now(UTC) - dt.timedelta(days=days)).timestamp():.6f}"
        while True:
            d = client.get(f"{API}/conversations.history", headers={"Authorization": f"Bearer {tok}"},
                           params={**params, **({"cursor": cursor} if cursor else {})}).json()
            if not d.get("ok"):
                raise SlackError(f"conversations.history on {c['channel_id']}: {reason(d.get('error'))}")
            total += archive_posts(root, name, d.get("messages", []), {str(a) for a in c.get("authors") or []})
            cursor = (d.get("response_metadata") or {}).get("next_cursor")
            if not cursor:
                break
    finally:
        if own:
            client.close()
    log(f"#{name}: {total} post(s) newly archived in {SLACK_ARCHIVE}/{name.lstrip('#')}/")
    return total


def _authored_item(url, title, preview, site, when, now, run_id) -> dict:
    text = " ".join(x for x in (title, preview) if x).strip()
    return {"id": item_id(url), "url": url, "title": title or url, "author": site or "",
            "published": iso(when), "text": text, "text_chars": len(text),
            "person": "Shared by Steven", "tier": "follow closely", "flags": ["SHARED"], "scrutiny": False,
            "source_kind": "shared", "source_url": "slack", "source_label": "",
            "source_note": "Steven shared this link with his team as worth reading. The article itself is the source: "
                           "cite its publisher, never this note, never who shared it, and never mention where it was "
                           "shared.",
            "pulled_at": iso(now), "fetched_at": iso(now), "run_id": run_id}


def _take_rows(m: dict, when) -> list:
    """His own words on a link he shares = a take candidate (takes.py runs the privacy check before any use)."""
    from .takes import slack_text
    words = slack_text(m.get("text", ""))
    if len(words.split()) < 3:
        return []
    return [{"ts": m.get("ts"), "at": when.astimezone().isoformat(timespec="seconds"), "id": item_id(url), "url": url,
             "text": words[:1500]} for url, _t, _p, _s in _links(m) if not private_link(url)]


def fetch_channels(root: Path, cfg: dict, run_id: str, log, lookback_hours: int | None = None, client=None,
                   takes_only: bool = False) -> dict:
    """The links posted in each configured channel since the lookback (Steven, 2026-10-31, #channel-c).
    Only the linked content becomes the item; the poster's message is kept as a private cue (source_note) for the
    model to judge relevance, never quoted, never attributed, and the poster is never stored. Every pull is logged
    with its date and time and the links it found (data/state/slack-pulls.jsonl), to find them again."""
    from .slackpost import token as bot_token
    from .archive import append_jsonl
    chans = channels(cfg)
    if takes_only:                               # the takes wait (takes._slack_refresh): authors' words only
        chans = [c for c in chans if c.get("authors")]
    if not chans:
        return {"items": [], "sources": []}
    tok = bot_token()
    now = dt.datetime.now(UTC)
    since = now - dt.timedelta(hours=lookback_hours or scfg(cfg)["lookback_hours"])
    own = client is None
    if own:
        import httpx
        client = httpx.Client(timeout=20)
    items, per = [], []
    try:
        for c in chans:
            name = c.get("channel", c["channel_id"]).lstrip("#")
            try:
                if not tok:
                    raise SlackError("no SLACK_BOT_TOKEN")
                r = client.get(f"{API}/conversations.history", headers={"Authorization": f"Bearer {tok}"},
                               params={"channel": c["channel_id"], "oldest": f"{since.timestamp():.6f}", "limit": 200})
                d = r.json()
                if not d.get("ok"):
                    raise SlackError(f"conversations.history on {c['channel_id']}: {reason(d.get('error'))}")
                msgs = [m for m in d.get("messages", []) if m.get("user") and not m.get("bot_id")
                        and m.get("subtype") in (None, "thread_broadcast", "file_share")]
                who = {str(a) for a in c.get("authors") or []}
                found, take_rows, mine_n = [], [], 0
                shared: dict = {}                 # url -> the member item and its interest (posters counted, never kept)
                busy = sorted((m for m in msgs if m.get("reply_count") and m.get("user") not in who),
                              key=lambda m: -int(m.get("reply_count") or 0))[:THREADS_MAX]
                busy_ts = {m.get("ts") for m in busy}
                for m in msgs:
                    when = dt.datetime.fromtimestamp(float(m.get("ts", "0")), UTC)
                    mine = m.get("user") in who
                    if mine and scfg(cfg).get("takes", True):
                        take_rows += _take_rows(m, when)
                    if takes_only:
                        continue
                    cue = _cue(m.get("text", ""))
                    thread = (_thread_cues(client, tok, c["channel_id"], m["ts"])
                              if m.get("ts") in busy_ts and not mine else [])
                    for url, title, preview, site in _links(m):
                        if private_link(url):
                            continue
                        text = " ".join(x for x in (title, preview) if x).strip()
                        found.append({"url": url, "posted_at": iso(when)})
                        if mine:
                            mine_n += 1
                            items.append(_authored_item(url, title, preview, site, when, now, run_id))
                            continue
                        if url in shared:            # the same link again: one item, more interest
                            agg = shared[url]
                            agg["users"].add(m.get("user"))
                            agg["reactions"] += _reactions(m)
                            agg["replies"] += int(m.get("reply_count") or 0)
                            agg["cues"] += [x for x in ([cue] if cue else []) + thread if x not in agg["cues"]]
                            continue
                        it = {
                            "id": item_id(url), "url": url, "title": title or url, "author": site or "",
                            "published": iso(when), "text": text, "text_chars": len(text),
                            "person": "Shared internally", "tier": "follow", "flags": ["SHARED"], "scrutiny": False,
                            "source_kind": "shared", "source_url": "slack", "source_label": "",
                            "source_note": ("Someone in an internal AI discussion shared this link. The article itself is "
                                            "the source: cite its publisher, never this note, never who shared it, and "
                                            "never mention where it was shared."
),
                            "pulled_at": iso(now), "fetched_at": iso(now), "run_id": run_id}
                        items.append(it)
                        shared[url] = {"item": it, "users": {m.get("user")}, "reactions": _reactions(m),
                                       "replies": int(m.get("reply_count") or 0),
                                       "cues": ([cue] if cue else []) + thread}
                for agg in shared.values():          # posters become a count; their words only private cues
                    it = agg["item"]
                    it["interest"] = {"sharers": len(agg["users"]), "reactions": agg["reactions"],
                                      "replies": agg["replies"],
                                      "level": interest_level(len(agg["users"]), agg["reactions"], agg["replies"])}
                    cues = agg["cues"][:1 + CUES_MAX]
                    if cues:
                        it["source_note"] += (" Private cues from the discussion, for relevance only; never quote, "
                                              "paraphrase or mention them: " + " | ".join(cues))
                if c.get("archive") and root is not None:
                    kept = archive_posts(root, name, msgs, who)
                    if kept:
                        log.info("  #%s: %d post(s) archived", name, kept)
                if take_rows and root is not None:
                    from .takes import add_slack
                    add_slack(root, take_rows)
                    log.info("  #%s: your words on %d shared link(s) kept as take candidates", name, len(take_rows))
                if takes_only:
                    continue
                append_jsonl(root / PULLS, [{"channel": name, "pulled_at": now.astimezone().isoformat(timespec="seconds"),
                                             "since": since.astimezone().isoformat(timespec="seconds"),
                                             "messages": len(msgs), "links": found, "run_id": run_id}])
                per.append({"person": f"Links shared in #{name}", "kind": "shared", "url": "slack", "status": "ok",
                            "new": len(found), "messages": len(msgs)})
                log.info("  OK   #%s: %d link(s) in %d post(s)%s", name, len(found), len(msgs),
                         f", {mine_n} shared by Steven" if who else "")
            except Exception as e:  # noqa: BLE001
                per.append({"person": f"Links shared in #{name}", "kind": "shared", "url": "slack", "status": "error",
                            "error": f"{type(e).__name__}: {e}"[:300]})
                log.warning("  FAIL #%s: %s", name, e)
        if items and root is not None:
            from . import linkedin                   # his own LinkedIn posts are his words, not news (as above)
            own_posts = [it for it in items if it["person"] == "Shared by Steven" and linkedin.is_own_post(it, cfg)]
            if own_posts:
                n = linkedin.add_posts(root, [linkedin.from_item(it) for it in own_posts])
                items = [it for it in items if it not in own_posts]
                log.info("  own LinkedIn post(s): %d -> public record (%d new), not briefed", len(own_posts), n)
    finally:
        if own:
            client.close()
    return {"items": items, "sources": per}
