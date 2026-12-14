"""The Readers page and the home page's engagement strip (Steven, 12-14: "keep the dashboard increasingly focused on
quality, usage, feedback and engagement").

The numbers are pipeline/weekly.py's (the Saturday email's), for the last 7 days beside the 7 before. Three of them
need a call: the subscriber list (the mail script), the bot's Slack posts and GoatCounter. Their answers are kept in
memory for 15 minutes (never on disk: the list holds addresses), so the page stays fast and the mail script is
called at most once a quarter hour. The home strip only reads what is already kept and asks for the rest after the
page has loaded. No addresses or names are shown: replies appear as their triage summary.
"""
from __future__ import annotations

import datetime as dt
import re
import threading
import time
from pathlib import Path

import yaml
from flask import render_template, request

from pipeline import weekly

TTL = 15 * 60            # seconds a live answer is kept
TTL_FAIL = 2 * 60        # a failed call is retried sooner
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


class NotLoaded(LookupError):
    pass


class Live:
    """The three live calls weekly.collect() makes, each answer kept for TTL seconds. Tests pass fakes in."""

    def __init__(self, lister=None, slack_call=None, visits_fn=None, ttl=TTL, clock=time.time):
        self._lister, self._slack, self._visits = lister, slack_call, visits_fn
        self.ttl, self.clock, self.cache, self.lock = ttl, clock, {}, threading.Lock()

    def _memo(self, key, fn, peek=False):
        now = self.clock()
        with self.lock:
            hit = self.cache.get(key)
        if hit and hit[0] > now:
            if isinstance(hit[1], Exception):
                raise hit[1]
            return hit[1]
        if peek:
            raise NotLoaded("loading")
        try:
            val, exp = fn(), now + self.ttl
        except Exception as e:  # noqa: BLE001 - kept briefly so a dead script is not called on every load
            val, exp = e, now + TTL_FAIL
        with self.lock:
            self.cache[key] = (exp, val, now)
        if isinstance(val, Exception):
            raise val
        return val

    def loaded_at(self):
        with self.lock:
            ats = [at for _, _, at in self.cache.values()]
        return dt.datetime.fromtimestamp(min(ats)).strftime("%H:%M") if ats else ""

    def clear(self):
        with self.lock:
            self.cache.clear()

    def calls(self, peek=False) -> dict:
        """-> the keyword arguments for weekly.collect(); with PEEK only kept answers are used (none is made)."""
        def lister(cfg):
            def f():
                if self._lister:
                    return self._lister(cfg)
                from pipeline import mailer
                return mailer.subscribers(cfg)
            return self._memo("subscribers", f, peek)

        def slack_call(client, method, **kw):
            def f():
                if self._slack:
                    return self._slack(client, method, **kw)
                from pipeline.slacksource import bot_call
                return bot_call(client, method, **kw)
            return self._memo(("slack", method, tuple(sorted(kw.items()))), f, peek)

        def visits_fn(cfg, start, end):
            try:
                return self._memo(("visits", start, end), lambda: (self._visits or weekly.visits)(cfg, start, end), peek)
            except NotLoaded:
                return {"note": "loading"}
            except Exception as e:  # noqa: BLE001
                return {"note": f"not read ({str(e)[:80]})"}
        return {"lister": lister, "slack_call": slack_call, "visits_fn": visits_fn}


def _clean(text: str) -> str:
    return EMAIL_RE.sub("[address]", text or "")


def _today() -> str:
    return dt.date.today().isoformat()


def weeks(root: Path, cfg: dict, live: Live, end: str = "", peek: bool = False) -> dict:
    """This week and last, side by side. END defaults to today."""
    end = end or _today()
    kw = live.calls(peek)
    if not cfg.get("email"):
        kw["lister"] = None          # weekly.collect's own "no email config"
    if not cfg.get("slack"):
        kw["slack_call"] = None
    m = weekly.collect(root, cfg, end, **kw)
    p = weekly.collect(root, cfg, weekly.previous(end), **kw)
    for it in m["feedback"]["items"]:
        it["summary"] = _clean(it["summary"])
    pending = any("loading" in str(x.get("error", "")) + str(x.get("note", ""))
                  for x in (m["subscribers"], m["slack"], m["visits"]))
    return {"m": m, "p": p, "rows": weekly.compare(m, p), "lines": weekly.lines(m), "pending": pending,
            "at": live.loaded_at()}


def register(app, root: Path, live: Live | None = None):
    live = app.config.setdefault("READERS_LIVE", live or Live())

    def cfg():
        try:
            return yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
        except (OSError, yaml.YAMLError):
            return {}

    @app.route("/readers")
    def readers_page():
        lv = app.config["READERS_LIVE"]
        if request.args.get("fresh"):
            lv.clear()
        return render_template("readers.html", w=weeks(root, cfg(), lv))

    @app.route("/partials/readers-strip")
    def readers_strip():
        return render_template("_readers_strip.html", w=weeks(root, cfg(), app.config["READERS_LIVE"]))

    @app.context_processor
    def strip():
        """home.html's strip: kept answers only, so the home page never waits on a call."""
        def readers_strip_now():
            try:
                return weeks(root, cfg(), app.config["READERS_LIVE"], peek=True)
            except Exception as e:  # noqa: BLE001 - the strip never takes the home page down
                return {"error": str(e)[:120]}
        return {"readers_strip_now": readers_strip_now}
