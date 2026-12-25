"""Holiday greetings (Steven, 2026-12-24: "tomorrow is christmas - we should probably have a bit of a jingle or
something at the top of the newsletter, podcast and what not"). Driven by config.yaml:

    holidays:
      "12-25": {name: Christmas, greeting: "...", spoken: "...", sound: bells}

Month-day keys, so a holiday recurs every year. On a matching day the email and the site page carry the greeting
line at the top, the podcast opens with a short bell motif (pipeline/sonic.py) and the host says the spoken line.
Everything is plain text insertion, never a model call, so a model cannot rewrite or drop it. No `holidays` block,
or a day that does not match: every function returns the empty value and nothing changes.

    today(cfg, day)           -> the holiday's dict for DAY ("YYYY-MM-DD"), or None
    greeting(cfg, day)        -> the written greeting ("" when none)
    spoken(cfg, day)          -> the spoken line ("" when none)
    sound(cfg, day)           -> the sound name ("bells") or ""
    prefix_parts(parts, cfg, day) -> parts with the spoken line at the start of the first part
    greeting_html(cfg, day)   -> the greeting as a paragraph for the site page ("" when none)
"""
from __future__ import annotations

import html as _html


def today(cfg: dict | None, day: str) -> dict | None:
    table = (cfg or {}).get("holidays")
    if not isinstance(table, dict) or not day:
        return None
    h = table.get(str(day)[5:10])
    return h if isinstance(h, dict) else None


def greeting(cfg: dict | None, day: str) -> str:
    h = today(cfg, day)
    return str(h.get("greeting") or "").strip() if h else ""


def spoken(cfg: dict | None, day: str) -> str:
    h = today(cfg, day)
    return str(h.get("spoken") or "").strip() if h else ""


def sound(cfg: dict | None, day: str) -> str:
    h = today(cfg, day)
    return str(h.get("sound") or "").strip() if h else ""


def prefix_parts(parts: list, cfg: dict | None, day: str) -> list:
    """The spoken line goes in front of the first part's text (once), before the usual opening."""
    line = spoken(cfg, day)
    if not line or not parts:
        return parts
    name, text = parts[0][0], parts[0][1]
    if str(text).lstrip().startswith(line):
        return parts
    return [(name, f"{line} {text}".strip())] + list(parts[1:])


def greeting_html(cfg: dict | None, day: str) -> str:
    g = greeting(cfg, day)
    return f'<p class="holiday"><b>{_html.escape(g)}</b></p>' if g else ""
