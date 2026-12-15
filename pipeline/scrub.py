"""Scrubbing shared by the public code export and the public docs: PRIVATE blocks out, owner details replaced
with neutral placeholders, and a scan for terms that must not appear. Generic: the owner's own values come from
owner.yaml; nothing private is named here."""
from __future__ import annotations

import re
from pathlib import Path

B, E = "PRIVATE" + "-BEGIN", "PRIVATE" + "-END"    # spelled apart so this file passes its own scan
BEGIN = re.compile(r"^\s*(?:#|//|<!--|\{#)\s*" + B + r"\b.*$")
END = re.compile(r"^\s*(?:#|//|<!--|\{#)\s*" + E + r"\b.*$")
TEXT = {".py", ".md", ".html", ".yaml", ".yml", ".txt", ".js", ".css", ".gs", ".svg", ".example", ".gitignore", ""}

LOCAL_URL = re.compile(r"https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?[^\s)<>\"']*", re.I)


def local_urls(text: str) -> str:
    """Public text never shows a local address (the hub's privacy scan refuses one): a URL on this Mac becomes plain
    words (2026-10-31: the X tool's address in the release notes stopped the hub export)."""
    return LOCAL_URL.sub("a local address on the Mac", text or "")


def strip_private(text: str) -> str:
    """Drop every private ... end-private block (marker lines included). Unbalanced markers raise."""
    out, depth = [], 0
    for ln in text.split("\n"):
        if BEGIN.match(ln):
            depth += 1
            continue
        if END.match(ln):
            if not depth:
                raise ValueError(f"{E} without {B}")
            depth -= 1
            continue
        if not depth:
            out.append(ln)
    if depth:
        raise ValueError(f"{B} without {E}")
    return "\n".join(out)


def substitutions(o: dict) -> list:
    """(pattern, replacement): the owner's addresses -> you@example.com forms, organization -> 'your firm'."""
    subs = []
    for a in sorted({*o.get("addresses", []), *o.get("forwarders", []), *o.get("extra_personal", []),
                     *o.get("share_addresses", []),
                     o.get("account", ""), o.get("briefing_account", "")} - {""}, key=len, reverse=True):
        local, dom = a.lower().split("@", 1)
        base = local.split("+", 1)[0]
        tag = "briefing" if base == (o.get("briefing_account") or "@").split("@")[0].split("+")[0].lower() else "you"
        subs.append((re.compile(re.escape(base) + r"(\+[\w-]+)?@" + re.escape(dom), re.I),
                     lambda m, t=tag: f"{t}{m.group(1) or ''}@example.com"))
    # 12-15: the public repo still named the accounts in shortened forms ("name+tag@", "(name@, other@)") and a
    # local part that reads like a domain on its own ("name.ai"). Those go the same way, after every full address.
    short, bare = {}, {}
    for a in sorted({*o.get("addresses", []), *o.get("forwarders", []), *o.get("extra_personal", []),
                     *o.get("share_addresses", []), o.get("account", ""), o.get("briefing_account", "")} - {""}):
        base = a.lower().split("@", 1)[0].split("+", 1)[0]
        tag = "briefing" if base == (o.get("briefing_account") or "@").split("@")[0].split("+")[0].lower() else "you"
        short[base] = tag
        if "." in base and len(base) > 5:
            bare[base] = "the briefing account" if tag == "briefing" else "your account"
    for base, tag in sorted(short.items(), key=lambda x: -len(x[0])):
        subs.append((re.compile(r"(?<![\w.+-])" + re.escape(base) + r"(\+[\w-]+)?@(?![\w-])", re.I),
                     lambda m, t=tag: f"{t}{m.group(1) or ''}@example.com"))
    for base, words in sorted(bare.items(), key=lambda x: -len(x[0])):
        subs.append((re.compile(r"(?<![\w.+/-])" + re.escape(base) + r"(?![\w@+-]|\.\w)", re.I), words))
    for d in o.get("org_domains") or []:
        subs.append((re.compile(r"(?<![\w-])" + re.escape(d) + r"\b", re.I), "example-firm.com"))
    if o.get("org"):
        subs.append((re.compile(r"\b" + re.escape(o["org"]) + r"(?: Capital)?('s)?\b"), lambda m: "your firm" + (m.group(1) or "")))
    return subs


def scrub(text: str, o: dict) -> str:
    text = strip_private(text)
    for pat, rep in substitutions(o):
        text = pat.sub(rep, text)
    return text


def _config(root: Path) -> dict:
    """config.yaml at root ({} without one: the public repo)."""
    import yaml
    try:
        return yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}
    except (OSError, ValueError):
        return {}


def slack_names(cfg: dict) -> dict:
    """{channel name, channel id or member id: neutral placeholder} for the Slack settings in config.yaml (12-15: the
    public repo named the team's channels and their ids). Placeholders are lettered in the originals' sorted order
    (#channel-a, C0EXAMPLEA, U0EXAMPLEA), so a test that sorts them still passes once scrubbed. A name with no '-' or
    '_' is replaced only as '#name' (a plain word stays)."""
    s = cfg.get("slack") or {}
    chans = [s.get("post") or {}, {"channel": s.get("channel")}, *(s.get("channels") or []), s.get("promo") or {}]
    names, ids, users = set(), set(), set()
    for c in chans:
        c = c if isinstance(c, dict) else {}
        if c.get("channel"):
            names.add(str(c["channel"]).lstrip("#"))
        if c.get("channel_id") and len(str(c["channel_id"])) > 5:
            ids.add(str(c["channel_id"]))
    for c in [s, *(s.get("channels") or [])]:
        for u in (c if isinstance(c, dict) else {}).get("authors") or []:
            if isinstance(u, str) and re.fullmatch(r"U[A-Z0-9]{6,}", u):
                users.add(u)
    letter = lambda i: "abcdefghijklmnopqrstuvwxyz"[i] if i < 26 else f"z{i}"  # noqa: E731
    out = {}
    for i, n in enumerate(sorted(names)):
        plain = not re.search(r"[-_]", n)
        out[f"#{n}" if plain else n] = ("#" if plain else "") + f"channel-{letter(i)}"
    out.update({c: f"C0EXAMPLE{letter(i).upper()}" for i, c in enumerate(sorted(ids))})
    out.update({u: f"U0EXAMPLE{letter(i).upper()}" for i, u in enumerate(sorted(users))})
    return out


def slack_scrub(text: str, names: dict) -> str:
    for k in sorted(names, key=len, reverse=True):
        text = re.sub(r"(?<![\w-])" + re.escape(k) + r"(?![\w-])", names[k], text)
    return text


def scan(out: Path, terms: list) -> list:
    pats = [(t, re.compile(r"(?<![\w])" + re.escape(t) + r"(?![\w])", re.I)) for t in terms]
    hits = []
    for p in sorted(out.rglob("*")):
        if ".git" in p.parts or not p.is_file() or (p.suffix not in TEXT and p.name != "np"):
            continue
        t = p.read_text("utf-8", errors="replace")
        for term, pat in pats:
            for m in pat.finditer(t):
                line = t.count("\n", 0, m.start()) + 1
                hits.append(f"{p.relative_to(out)}:{line}: {term}")
    return hits
