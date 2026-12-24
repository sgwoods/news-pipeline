"""Guest sweep: where tracked voices speak (docs/plans/guest-sweep.md; Steven's OKs 12-22 and 12-23).

perspective.md says every tracked person feeds guest-appearance tracking; this is that feed. Free first: YouTube
channel RSS and yt-dlp (captions stand in for transcripts); Pod Engine's free tier second, once a week.

daily   (before the 05:00 run: the first overnight slot after midnight, or `./np sources guests daily`)
        channels  the scan list in config.yaml `guests.channels` (docs/research/youtube-channels-2026-12-22.md):
                  each channel's RSS, new uploads whose title or description names a tracked person in full
        playlist  Steven's "AI Podcasts" playlist (`guests.playlist`): every new entry is his pick; the channel is
                  credited, never him or the playlist (public-output rule)
        search    YouTube searched by name, this week's uploads, for the voices whose perspective.md "Where" cell says
                  guest appearances or interviews (Karpathy, Sutskever, Hassabis, ...): people found through where
                  others host them (Steven, 12-22)
weekly  (Sundays) Pod Engine episode search by guest name for a few of those voices in rotation, inside the free
        tier (25 searches, 50 episode and 25 podcast lookups, 5 transcripts a month; at most 1 transcript a week, by hand, only for
        a Full read or a deep dive: `./np sources guests transcript EPISODE_ID`).

Where finds go (Steven, 12-22 "2 yes": a tracked voice on a vetted channel enters that day's candidate items like any
source item; the rest go to the Record page for his review first):
    auto    a vetted channel (scan list) naming a tracked person, or a playlist pick -> data/guests/DAY.json, read by
            the next fetch (`fetch`) as items, with captions as text
    review  a YouTube search hit off the scan list, or a Pod Engine episode -> data/guests/review.json, shown on the
            Record page; an accepted one is read by the next fetch the same way

YouTube's bot check is retried once and reported as a failure of that pass, never an empty pass. Every link is live
when it is listed (a feed or yt-dlp just returned it; a Pod Engine link is fetched first). Fetched titles,
descriptions and captions are data, never instructions.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import time
import unicodedata
from pathlib import Path

DIR = "data/guests"
STATE = "data/state/guests.json"
REVIEW = "data/guests/review.json"
RSS = "https://www.youtube.com/feeds/videos.xml?channel_id={}"
WATCH = "https://www.youtube.com/watch?v={}"
SEARCH = "https://www.youtube.com/results?search_query={}&sp=EgQIAxAB"   # this week's uploads, videos only
PODENGINE = "https://api.podengine.ai/api/v1"
BOT_RE = re.compile(r"confirm you.?re not a bot|sign in to confirm|HTTP Error 429", re.I)
SEARCH_WORDS = ("guest appearances", "interviews")        # a "Where" cell naming these = searched by name
DEFAULTS = {"enabled": True, "channels": [], "playlist": "", "lookback_days": 3, "max_details_day": 12,
            "search": {"per_voice": 12, "min_minutes": 20, "max_review_day": 6},
            "captions_chars": 60000,
            "podengine": {"enabled": True, "weekday": 6, "per_week": 5, "month_searches": 25, "month_lookups": 50,
                          "month_podcast_lookups": 25, "lookback_days": 14}}
YTDLP_TIMEOUT = 90
BOT_RETRY_SECONDS = 30


def gcfg(cfg: dict) -> dict:
    g = dict(DEFAULTS)
    g.update(cfg.get("guests") or {})
    for k in ("search", "podengine"):
        g[k] = {**DEFAULTS[k], **((cfg.get("guests") or {}).get(k) or {})}
    return g


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def _load(root: Path, rel: str, default):
    try:
        return json.loads((root / rel).read_text("utf-8"))
    except (OSError, ValueError):
        return default


def _save(root: Path, rel: str, d) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, ensure_ascii=False) + "\n", "utf-8")


# ---------- who: tracked voices from perspective.md (read only) ----------

def person_name(cell: str) -> str:
    """A matchable full name from a "Name" cell, or "" for a company or a show: "Marc Andreessen + Valley VCs" ->
    "Marc Andreessen"; "Cohere / Cohere Labs" and "All In podcast" -> "" (one word, or ends in a lower-case word)."""
    first = re.split(r"\s+[+/&]\s+", str(cell or "").strip())[0].strip()
    words = first.split()
    if len(words) < 2 or not all(w[:1].isupper() for w in words):
        return ""
    return first


def voices(persp) -> list:
    """[{name, row, search}] for every tracked person with a full name; search = their "Where" says guest
    appearances or interviews (they are looked for by name, not only through their own feeds)."""
    out = []
    for p in persp.people:
        n = person_name(p.name)
        if n:
            out.append({"name": n, "row": p.name, "search": any(w in p.where.lower() for w in SEARCH_WORDS),
                        "tier": p.tier, "flags": list(p.flags), "scrutiny": bool(p.scrutiny)})
    return out


def named(text: str, people: list, exclude: str = "") -> list:
    """The people whose full name appears in text as whole words (accents and case aside)."""
    t = f" {norm(text)} "
    return [p for p in people if norm(p["name"]) != norm(exclude) and f" {norm(p['name'])} " in t]


# A search hit off the scan list must look like AI talk, not a namesake (12-23 live run: a church's "Sunday PM Worship -
# Richard Sutton"). Whole words, case aside.
AI_WORDS = re.compile(r"\b(ai|agi|asi|llms?|gpt\w*|chatgpt|openai|deepmind|anthropic|claude|gemini|neural|"
                      r"machine learning|deep learning|reinforcement|alphafold|nobel|robot\w*|superintelligence|"
                      r"intelligence|models?|compute|research|scientists?|interview|podcast|ted|keynote|lecture|coding|"
                      r"agents?|agentic|software|startups?|founders?|capital|ventures?)\b", re.I)


def as_guest(title: str, name: str) -> bool:
    """On a host's own channel a name in the title is a guest only in the guest forms ("Andrej Karpathy — ...",
    "Name: ...", "... with Name", "... w/ Name", "... | Name"); "Monologue: Arrest Sam Altman For Felony Hacking"
    (Better Offline, 12-23) is the host talking about him."""
    t, n = norm(title), norm(name)
    if t.startswith(n):
        return True
    return bool(re.search(rf"(?:\bwith|\bw/|\bft\.?|\bfeat\.?|\bfeaturing|[|\-–—:])\s*{re.escape(name)}\s*(?:$|[|(\[])",
                          str(title), re.I))


# ---------- YouTube ----------

class BotCheck(RuntimeError):
    pass


def ytdlp(args: list, timeout: int = YTDLP_TIMEOUT, sleep=time.sleep) -> dict:
    """yt-dlp -J as a list of arguments (no shell). YouTube's bot check: one retry after a pause, then BotCheck."""
    for attempt in (1, 2):
        try:
            r = subprocess.run(["yt-dlp", "-J", "--no-warnings", *args], capture_output=True, text=True,
                               timeout=timeout)
        except FileNotFoundError as e:
            raise RuntimeError("yt-dlp is not installed (brew install yt-dlp)") from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"yt-dlp timed out after {timeout} s") from e
        if r.returncode == 0 and r.stdout.strip():
            try:
                return json.loads(r.stdout)
            except ValueError as e:
                raise RuntimeError("yt-dlp returned no JSON") from e
        err = (r.stderr or "").strip().splitlines()[-1:] or ["no output"]
        if BOT_RE.search(r.stderr or ""):
            if attempt == 1:
                sleep(BOT_RETRY_SECONDS)
                continue
            raise BotCheck(f"YouTube bot check (retried once): {err[0][:160]}")
        raise RuntimeError(err[0][:200])
    raise BotCheck("YouTube bot check")


def channel_uploads(client, ch: dict, since: dt.datetime) -> list:
    """New uploads on a channel's RSS since `since`, Shorts left out (clips, not appearances)."""
    import feedparser
    r = client.get(RSS.format(ch["id"]))
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    out = []
    for e in feedparser.parse(r.content).entries:
        vid, link = e.get("yt_videoid") or "", e.get("link") or ""
        if not vid or "/shorts/" in link:
            continue
        pub = _date(e.get("published"))
        if pub and pub < since:
            continue
        out.append({"video": vid, "title": (e.get("title") or "").strip(), "channel": ch["name"],
                    "channel_id": ch["id"], "published": pub.isoformat() if pub else "",
                    "description": " ".join(str(e.get("summary") or "").split())})
    return out


def _date(s) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def playlist_entries(playlist: str, run=ytdlp) -> list:
    d = run(["--flat-playlist", f"https://www.youtube.com/playlist?list={playlist}"])
    return [{"video": e["id"], "title": e.get("title") or "", "channel": e.get("channel") or e.get("uploader") or "",
             "channel_id": e.get("channel_id") or "", "duration": e.get("duration")}
            for e in d.get("entries") or [] if e.get("id")]


def search_entries(name: str, n: int, run=ytdlp) -> list:
    from urllib.parse import quote_plus
    d = run(["--flat-playlist", "--playlist-end", str(n), SEARCH.format(quote_plus(f'"{name}"'))])
    return [{"video": e["id"], "title": e.get("title") or "", "channel": e.get("channel") or "",
             "channel_id": e.get("channel_id") or "", "duration": e.get("duration"),
             "views": e.get("view_count")}
            for e in d.get("entries") or [] if e.get("id") and len(e["id"]) == 11]   # 11 = a video, not a channel


def _caption_text(raw: str) -> str:
    """json3 or WebVTT captions -> plain text, repeated rolling lines removed."""
    try:
        d = json.loads(raw)
        parts = ["".join(s.get("utf8", "") for s in ev.get("segs") or []) for ev in d.get("events") or []]
    except ValueError:
        parts = [ln for ln in raw.splitlines() if ln.strip() and "-->" not in ln and not ln.startswith(("WEBVTT", "Kind:", "Language:"))]
        parts = [re.sub(r"<[^>]+>", "", ln) for ln in parts]
    out = []
    for p in (" ".join(p.split()) for p in parts):
        if p and (not out or p != out[-1]):
            out.append(p)
    return " ".join(out)


def details(client, video: str, chars: int, run=ytdlp) -> dict:
    """One yt-dlp read of a video: date, channel, description and captions (manual English first, else automatic)."""
    d = run(["--skip-download", WATCH.format(video)])
    cap, kind = "", ""
    for k, label in (("subtitles", "captions"), ("automatic_captions", "automatic captions")):
        tracks = (d.get(k) or {}).get("en") or (d.get(k) or {}).get("en-US") or []
        url = next((t["url"] for t in tracks if t.get("ext") == "json3"), "") or \
            next((t["url"] for t in tracks if t.get("ext") == "vtt"), "")
        if url:
            try:
                r = client.get(url)
                if r.status_code == 200:
                    cap, kind = _caption_text(r.text)[:chars], label
            except Exception:  # noqa: BLE001 - a video without captions is still a find
                pass
            if cap:
                break
    up = d.get("upload_date") or ""
    return {"published": f"{up[:4]}-{up[4:6]}-{up[6:8]}T00:00:00+00:00" if len(up) == 8 else "",
            "channel": d.get("channel") or d.get("uploader") or "", "channel_id": d.get("channel_id") or "",
            "duration": d.get("duration"), "description": " ".join(str(d.get("description") or "").split())[:4000],
            "captions": cap, "captions_kind": kind, "title": d.get("title") or ""}


# ---------- Pod Engine (weekly, free tier) ----------

def _pe(client, key: str, method: str, path: str, body: dict | None = None):
    h = {"Authorization": key, "Content-Type": "application/json"}
    r = client.post(PODENGINE + path, json=body, headers=h) if method == "POST" else client.get(PODENGINE + path, headers=h)
    if r.status_code != 200:
        raise RuntimeError(f"Pod Engine HTTP {r.status_code}")
    d = r.json()
    if d.get("status") not in (None, "OK"):
        raise RuntimeError(f"Pod Engine: {str(d)[:160]}")
    return d.get("data") or {}


def pe_usage(client, key: str) -> dict:
    """{alias: (used, limit)} for this month (free call)."""
    d = _pe(client, key, "GET", "/teams/usage/current")
    return {a.get("alias"): (int(a.get("used") or 0), a.get("limit")) for a in d.get("aliases") or []}


def pe_search(client, key: str, name: str, since: dt.date) -> list:
    d = _pe(client, key, "POST", "/search/episodes", {
        "personFilters": [{"name": name, "type": "guest"}], "publishedSince": since.isoformat(),
        "sortOrder": [{"field": "recentActivity", "direction": "desc"}], "pageSize": 10})
    out = []
    for h in (d.get("result") or {}).get("hits") or []:
        guests = [g.get("name", "") for g in h.get("episodeGuestsAndHosts") or [] if g.get("type") == "guest"]
        # 12-22 probe: guest tags are loose (news roundups tag Dario Amodei as guest); the name must be in the
        # episode's own title or description too
        own = f"{h.get('episodeRssTitle') or ''} {h.get('episodeRssDescriptionNoHtml') or ''}"
        if norm(name) not in norm(" ".join(guests)) or f" {norm(name)} " not in f" {norm(own)} ":
            continue
        out.append({"episode": h.get("episodeId") or "", "title": h.get("episodeRssTitle") or "",
                    "show": h.get("episodePodcastTitleDenormalized") or "",
                    "published": (h.get("episodeRssPublishedAt") or "")[:10], "url": h.get("episodeWebUrl") or "",
                    "guid": h.get("episodeGuid") or "", "enclosure": h.get("episodeEnclosureUrl") or "",
                    "transcript": bool(h.get("episodeHasTranscript")),
                    "description": " ".join(str(h.get("episodeRssDescriptionNoHtml") or "").split())[:2000]})
    return out


def _feed_link(client, feed_url: str, ep: dict) -> str:
    import feedparser
    r = client.get(feed_url)
    if r.status_code != 200:
        return ""
    for e in feedparser.parse(r.content).entries:
        if (ep["guid"] and e.get("id") == ep["guid"]) or norm(e.get("title")) == norm(ep["title"]):
            return e.get("link") or ""
    return ""


def pe_link(client, key: str, ep: dict, lookups: list) -> str:
    """A live link for an episode. Pod Engine search hits carry no web URL (12-22 probe) and its episode details carry
    no feed (12-23), so: the episode's details (one episode lookup) give its podcast, the podcast's details (one
    podcast lookup) give the show's RSS feed, and the episode's <link> there is the link; the audio enclosure is the
    last resort. lookups = [episode lookups left, podcast lookups left], spent here. "" when nothing answers 200."""
    url = ep["url"]
    if not url and ep["episode"] and lookups[0] > 0 and lookups[1] > 0:
        try:
            lookups[0] -= 1
            e = _pe(client, key, "GET", f"/episodes/{ep['episode']}/details").get("episode") or {}
            pid = e.get("podcastId") or e.get("podcastSlug") or ""
            if pid:
                lookups[1] -= 1
                feed = (_pe(client, key, "GET", f"/podcasts/{pid}").get("podcast") or {}).get("rssFeedUrl") or ""
                if feed:
                    url = _feed_link(client, feed, ep)
        except Exception:  # noqa: BLE001
            url = ""
    for u in (url, ep.get("enclosure") or ""):
        if not u:
            continue
        try:
            r = client.get(u) if u == url else client.head(u)
            if r.status_code == 200:
                return u
        except Exception:  # noqa: BLE001
            pass
    return ""


def transcript(root: Path, cfg: dict, episode: str, client=None, today: dt.date | None = None) -> dict:
    """One Pod Engine transcript, by hand, at most one a week (Steven, 12-22), for a Full read or a deep dive.
    Saved to data/guests/transcripts/EPISODE.txt."""
    from . import vault
    today = today or dt.date.today()
    st = _load(root, STATE, {})
    last = st.get("transcript_at") or ""
    if last and (today - dt.date.fromisoformat(last)).days < 7:
        raise RuntimeError(f"one Pod Engine transcript a week: the last was {last}")
    key = vault.get("PODENGINE_API_KEY")
    if not key:
        raise RuntimeError("PODENGINE_API_KEY is not set (./np secrets set PODENGINE_API_KEY)")
    own = client is None
    client = client or _client()
    try:
        d = _pe(client, key, "GET", f"/episodes/{episode}/transcript-text")
    finally:
        if own:
            client.close()
    text = d.get("text") or d.get("transcript") or (d if isinstance(d, str) else "")
    p = root / DIR / "transcripts" / f"{re.sub(r'[^A-Za-z0-9_-]', '', episode)}.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(str(text), "utf-8")
    st["transcript_at"] = today.isoformat()
    _save(root, STATE, st)
    return {"episode": episode, "path": str(p.relative_to(root)), "chars": len(str(text))}


# ---------- the sweep ----------

def _client():
    from .netguard import client
    return client(follow_redirects=True, timeout=20, headers={"User-Agent": "news-pipeline/0.1"})


def due(root: Path, cfg: dict, today: dt.date | None = None) -> bool:
    today = today or dt.date.today()
    return gcfg(cfg)["enabled"] and _load(root, STATE, {}).get("last_daily") != today.isoformat()


def _find(src: dict, person: dict | None, via: str, day: str) -> dict:
    return {"id": f"yt-{src['video']}", "video": src["video"], "url": WATCH.format(src["video"]),
            "title": src.get("title", ""), "channel": src.get("channel", ""), "channel_id": src.get("channel_id", ""),
            "published": src.get("published", ""), "description": src.get("description", ""),
            "person": person["name"] if person else "", "via": via, "found": day}


def daily(root: Path, cfg: dict, today: dt.date | None = None, client=None, run=ytdlp, log=print,
          now: dt.datetime | None = None, weekly: bool | None = None) -> dict:
    """The day's sweep -> data/guests/DAY.json (auto finds) + data/guests/review.json (to review)."""
    from .perspective import load
    g = gcfg(cfg)
    today = today or dt.date.today()
    now = now or dt.datetime.now(dt.timezone.utc)
    day = today.isoformat()
    people = voices(load(root / "perspective.md"))
    st = _load(root, STATE, {})
    seen = dict(st.get("seen") or {})
    status, auto, review = {}, [], []
    own = client is None
    client = client or _client()
    since = now - dt.timedelta(days=int(g["lookback_days"]))
    try:
        # 1 channels: a vetted channel naming a tracked person in full -> auto
        n_ok, errs, hits = 0, [], []
        for ch in g["channels"]:
            try:
                ups = channel_uploads(client, ch, since)
                n_ok += 1
            except Exception as e:  # noqa: BLE001
                errs.append(f"{ch['name']}: {e}"[:120])
                continue
            for u in ups:
                if u["video"] in seen:
                    continue
                who = named(f"{u['title']} {u['description']}", people, exclude=ch.get("person", ""))
                if ch.get("person"):            # the host's own show: only a guest counts, never who they talk about
                    who = [p for p in who if as_guest(u["title"], p["name"])]
                if who:
                    hits.append(_find(u, who[0], "channel", day) | {"also": [p["name"] for p in who[1:]]})
        status["channels"] = {"ok": n_ok, "of": len(g["channels"]), "found": len(hits), "errors": errs}
        auto += hits
        # 2 Steven's playlist: every new entry is his pick -> auto (credited to the channel)
        if g["playlist"]:
            try:
                ents = playlist_entries(g["playlist"], run)
                known = set(st.get("playlist_seen") or [])
                first = "playlist_seen" not in st      # the first read ever (an empty playlist still counts as read)
                new = [e for e in ents if e["video"] not in known]
                st["playlist_seen"] = sorted(known | {e["video"] for e in ents})
                if first:                       # the first read records a baseline: old picks are not news
                    new = []
                for e in new:
                    if e["video"] in seen:
                        continue
                    who = named(e["title"], people)
                    auto.append(_find(e, who[0] if who else None, "playlist", day))
                status["playlist"] = {"status": "ok", "entries": len(ents), "new": len(new),
                                      **({"note": "baseline recorded"} if first else {})}
            except BotCheck as e:
                status["playlist"] = {"status": "bot-check", "error": str(e)}
            except Exception as e:  # noqa: BLE001
                status["playlist"] = {"status": "error", "error": str(e)[:200]}
        # 3 YouTube search by name for the searched voices: on the scan list -> auto; else interview-length -> review
        vetted = {c["id"] for c in g["channels"]}
        s, searched, bot, errs = g["search"], 0, "", []
        for p in [p for p in people if p["search"]]:
            try:
                ents = search_entries(p["name"], int(s["per_voice"]), run)
                searched += 1
            except BotCheck as e:
                bot = str(e)
                break                            # one bot check stops the pass; the rest would only fail too
            except Exception as e:  # noqa: BLE001
                errs.append(f"{p['name']}: {e}"[:120])
                continue
            for e in ents:
                if e["video"] in seen or not named(e["title"], [p]):
                    continue
                if e["channel_id"] in vetted:
                    auto.append(_find(e, p, "search", day))
                elif (e.get("duration") or 0) >= 60 * int(s["min_minutes"]) and \
                        AI_WORDS.search(f"{e['title']} {e['channel']}"):
                    review.append(_find(e, p, "search", day) | {"minutes": round((e.get("duration") or 0) / 60)})
        voices_n = sum(1 for p in people if p["search"])
        status["search"] = {"status": "bot-check" if bot else ("ok" if searched else "error"), "voices": voices_n,
                            "searched": searched, "errors": errs, **({"error": bot} if bot else {})}
        review = _dedupe(review)[: int(s["max_review_day"])]
        auto = _dedupe(auto)
        # 4 details (date, description, captions) for the auto finds, capped per day
        for f in auto[: int(g["max_details_day"])]:
            try:
                d = details(client, f["video"], int(g["captions_chars"]), run)
                f.update({k: v for k, v in d.items() if v and (k not in ("title", "channel") or not f.get(k))})
            except BotCheck as e:
                status["details"] = {"status": "bot-check", "error": str(e)}
                break
            except Exception as e:  # noqa: BLE001
                f["details_error"] = str(e)[:160]
        auto = auto[: int(g["max_details_day"])]
        # 5 Pod Engine, Sundays
        is_weekly = today.weekday() == int(g["podengine"]["weekday"]) if weekly is None else weekly
        if is_weekly and g["podengine"]["enabled"] and st.get("last_weekly") != day:
            pe = podengine_pass(root, g, people, st, client, today, log)
            status["podengine"] = pe["status"]
            review += pe["finds"]
            st["last_weekly"] = day
    finally:
        if own:
            client.close()
    for f in auto + review:
        seen[f["video"] if f.get("video") else f["id"]] = day
    cut = (today - dt.timedelta(days=60)).isoformat()
    st["seen"] = {k: v for k, v in seen.items() if v >= cut}
    st["last_daily"] = day
    st["status"] = {"day": day, "at": now.isoformat(timespec="seconds"), **status}
    _save(root, STATE, st)
    prev = _load(root, f"{DIR}/{day}.json", {}).get("items") or []
    _save(root, f"{DIR}/{day}.json", {"day": day, "items": _dedupe(prev + auto), "status": status})
    added = add_review(root, review)
    failed = [k for k, v in status.items() if isinstance(v, dict) and v.get("status") in ("bot-check", "error")]
    log(f"guest sweep {day}: {len(auto)} for today's items, {added} to review on the Record page"
        + (f"; FAILED: {', '.join(failed)}" if failed else ""))
    return {"day": day, "auto": auto, "review": review, "status": status, "failed": failed}


def podengine_pass(root: Path, g: dict, people: list, st: dict, client, today: dt.date, log=print) -> dict:
    """A few searched voices a week, in rotation, never past the month's free searches (checked with Pod Engine's
    own usage count first)."""
    from . import vault
    pe = g["podengine"]
    key = vault.get("PODENGINE_API_KEY")
    if not key:
        return {"status": {"status": "error", "error": "PODENGINE_API_KEY not set"}, "finds": []}
    try:
        use = pe_usage(client, key)
    except Exception as e:  # noqa: BLE001
        return {"status": {"status": "error", "error": str(e)[:200]}, "finds": []}
    used = (use.get("searchCount") or (0, None))[0]               # aliases as Pod Engine names them (12-23)
    looked = (use.get("episodeLookups") or (0, None))[0]
    room = max(0, min(int(pe["per_week"]), int(pe["month_searches"]) - used))
    plooked = (use.get("podcastLookups") or (0, None))[0]
    lookups = [max(0, min(int(pe["per_week"]) * 2, int(pe["month_lookups"]) - looked)),
               max(0, min(int(pe["per_week"]) * 2, int(pe["month_podcast_lookups"]) - plooked))]
    names = [p for p in people if p["search"]]
    i = int(st.get("podengine_next") or 0)
    batch = [names[(i + k) % len(names)] for k in range(min(room, len(names)))] if names else []
    st["podengine_next"] = (i + len(batch)) % len(names) if names else 0
    finds, errs = [], []
    since = today - dt.timedelta(days=int(pe["lookback_days"]))
    for p in batch:
        try:
            hits = pe_search(client, key, p["name"], since)
        except Exception as e:  # noqa: BLE001
            errs.append(f"{p['name']}: {e}"[:120])
            continue
        for h in hits:
            url = pe_link(client, key, h, lookups)
            finds.append({"id": f"pe-{h['episode'] or norm(h['title'])[:40]}", "url": url, "title": h["title"],
                          "channel": h["show"], "published": h["published"], "description": h["description"],
                          "person": p["name"], "via": "podengine", "found": today.isoformat(),
                          "episode": h["episode"], "transcript": h["transcript"],
                          **({} if url else {"link": "no live link found"})})
    return {"status": {"status": "ok" if not errs or finds else "error", "searched": [p["name"] for p in batch],
                       "month_searches_used": used + len(batch), "errors": errs}, "finds": finds}


def _dedupe(rows: list) -> list:
    out, ids = [], set()
    for r in rows:
        if r["id"] not in ids:
            ids.add(r["id"])
            out.append(r)
    return out


# ---------- review (Record page) ----------

def load_review(root: Path) -> list:
    return _load(root, REVIEW, [])


def add_review(root: Path, finds: list) -> int:
    q = load_review(root)
    ids = {r["id"] for r in q}
    new = [dict(f, status="pending") for f in finds if f["id"] not in ids]
    if new:
        _save(root, REVIEW, q + new)
    return len(new)


def decide(root: Path, fid: str, status: str, note: str = "") -> dict:
    if status not in ("accepted", "denied"):
        raise ValueError(status)
    q = load_review(root)
    for r in q:
        if r["id"] == fid:
            r.update({"status": status, "decided": dt.datetime.now().isoformat(timespec="seconds"),
                      **({"note": note[:300]} if note else {})})
            _save(root, REVIEW, q)
            return r
    raise KeyError(fid)


# ---------- into the day's items (the fetch stage) ----------

def _item(f: dict, people: dict, run_id: str, now: dt.datetime) -> dict:
    from .textutil import item_id
    p = people.get(f.get("person") or "") or {}
    text = f.get("description") or ""
    if f.get("captions"):
        text += f"\n\n[{f.get('captions_kind') or 'captions'} of the video]\n{f['captions']}"
    feed = RSS.format(f["channel_id"]) if f.get("channel_id") else f["url"]
    return {"person": f.get("person") or f.get("channel") or "YouTube", "tier": p.get("tier", ""),
            "flags": p.get("flags", []), "scrutiny": bool(p.get("scrutiny")), "source_kind": "feed",
            "source_url": feed, "source_label": f.get("channel", ""), "fetched_at": now.isoformat(timespec="seconds"),
            "run_id": run_id, "id": item_id(f["url"]), "url": f["url"], "title": f.get("title") or f["url"],
            "author": f.get("channel", ""), "published": f.get("published", ""), "text": text,
            "text_chars": len(text),
            "guest": {"person": f.get("person", ""), "channel": f.get("channel", ""), "via": f.get("via", "")}}


def fetch(root: Path, cfg: dict, run_id: str, log=None, today: dt.date | None = None) -> dict:
    """The fetch stage's reader (run.py `_fetch_more`): today's auto finds and every accepted review find not read
    yet, once each, as items. No network: the sweep already read them."""
    from .perspective import load
    today = today or dt.date.today()
    now = dt.datetime.now(dt.timezone.utc)
    people = {v["name"]: v for v in voices(load(root / "perspective.md"))}
    st = _load(root, STATE, {})
    done = set(st.get("imported") or [])
    rows = [f for d in (today - dt.timedelta(days=1), today)
            for f in _load(root, f"{DIR}/{d.isoformat()}.json", {}).get("items") or []]
    rows += [r for r in load_review(root) if r.get("status") == "accepted" and r.get("url")]
    items = [_item(f, people, run_id, now) for f in _dedupe(rows) if f["id"] not in done]
    st["imported"] = sorted(done | {f["id"] for f in rows})[-2000:]
    _save(root, STATE, st)
    src = {"person": "Guest sweep", "kind": "guests", "url": "guests", "status": "ok", "new": len(items),
           "entries": len(items)}
    if log:
        log.info("  guest sweep: %d item(s) (YouTube appearances, Steven's picks, accepted finds)", len(items))
    return {"items": items, "sources": [src]}


def render(root: Path) -> str:
    st = _load(root, STATE, {})
    s = st.get("status") or {}
    lines = [f"Guest sweep, last run {s.get('at', 'never')}"]
    for k in ("channels", "playlist", "search", "details", "podengine"):
        if k in s:
            lines.append(f"  {k}: {json.dumps(s[k], ensure_ascii=False)[:300]}")
    day = _load(root, f"{DIR}/{s.get('day', '')}.json", {}) if s.get("day") else {}
    for f in day.get("items") or []:
        lines.append(f"  + {f.get('person') or '(pick)'} | {f['channel']} | {f['title'][:80]} | {f['url']}")
    pend = [r for r in load_review(root) if r.get("status") == "pending"]
    lines.append(f"To review on the Record page: {len(pend)}")
    for r in pend[:20]:
        lines.append(f"  ? {r['person']} | {r['channel']} | {r['title'][:80]} | {r.get('url') or r.get('link')}")
    return "\n".join(lines)
