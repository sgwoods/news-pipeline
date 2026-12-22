"""When Claude Code's sign-in ends, watched ahead of time (Steven, 12-22: "lets add the signin warning well in advance
(monitor and advise) on the dashboard and on email two days ahead if we forget").

Found 12-22 after a Claude Code upgrade: `claude -p` printed "this sign-in ends between 2026-12-24 and 2026-12-27 ...
Renewing it does not move those dates". When it lapses every `claude -p` call fails, and the edition, podcast and
deep dive go out degraded. Nothing watched for it.

`check` runs `claude auth status --text` (the same environment the pipeline's `claude -p` gets) and keeps only the
sign-in end dates, never the account's email or ids, in data/state/claude-auth.json. The earliest date counts.
    WARN_DAYS   the Home board's Claude CLI tile turns amber (pipeline/health.py)
    EMAIL_DAYS  the evening check sends the "claude-signin" action-needed email, once a day (run.py, pipeline/alerts.py)
A long-lived token from `claude setup-token`, kept in the Keychain as CLAUDE_CODE_OAUTH_TOKEN, is passed to `claude
-p` (pipeline/llm.py); then the status may show no end date, and nothing warns.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
from pathlib import Path

STATE = "data/state/claude-auth.json"
WARN_DAYS = 7
EMAIL_DAYS = 2
_ENDS = re.compile(r"Sign-in ends:\s*(?:between\s+(\d{4}-\d\d-\d\d)\s+and\s+(\d{4}-\d\d-\d\d)|(\d{4}-\d\d-\d\d))")


def parse(text: str) -> dict:
    """`claude auth status --text` -> {"earliest", "latest"} (ISO dates), {} when it shows no end date."""
    m = _ENDS.search(text or "")
    if not m:
        return {}
    a, b, one = m.groups()
    return {"earliest": a or one, "latest": b or one}


def days_left(rec: dict, today: dt.date) -> int | None:
    e = (rec or {}).get("earliest")
    return (dt.date.fromisoformat(e) - today).days if e else None


def check(root: Path, today: dt.date | None = None, run=subprocess.run) -> dict:
    """Ask the CLI, keep the dates (and nothing else), return the record. A CLI that can't answer leaves the last one."""
    today = today or dt.date.today()
    try:
        from .llm import ClaudeCode
        env = ClaudeCode.safe_env()
    except Exception:  # noqa: BLE001
        env = None
    try:
        r = run(["claude", "auth", "status", "--text"], capture_output=True, text=True, timeout=60, env=env)
        out = (r.stdout or "") + (r.stderr or "")
    except Exception as e:  # noqa: BLE001
        return {**load(root), "error": f"{type(e).__name__}"[:60]}
    rec = {**parse(out), "checked": today.isoformat(), "token": "CLAUDE_CODE_OAUTH_TOKEN" in (env or {})}
    rec["days_left"] = days_left(rec, today)
    p = root / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(rec, indent=1) + "\n", "utf-8")
    return rec


def load(root: Path) -> dict:
    try:
        return json.loads((root / STATE).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def note(rec: dict, today: dt.date) -> str:
    """'' when there is nothing to say; else one line for the tile or the email."""
    n = days_left(rec, today)
    if n is None or n > WARN_DAYS:
        return ""
    when = rec["earliest"] if rec.get("earliest") == rec.get("latest") else f"{rec['earliest']} to {rec['latest']}"
    if n < 0:
        return f"Claude sign-in may have ended ({when}): run `claude auth login` on the Mac"
    return (f"Claude sign-in ends {when} (in {n} day{'s' if n != 1 else ''} at the earliest): run `claude auth login` "
            "on the Mac before then")
