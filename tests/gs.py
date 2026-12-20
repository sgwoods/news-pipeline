"""Reading the mail script (scripts/apps-script/Code.gs) in tests without tying them to its exact wording or
layout (Steven, 12-19: yes to loosening the exact-string tests). The security checks (callback names, tokens,
the key check before an action, escaping) still look for the exact code; everything else goes through these."""
import re
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "scripts" / "apps-script" / "Code.gs"


def load() -> str:
    return PATH.read_text("utf-8")


def norm(s: str) -> str:
    """Whitespace and quote style don't matter."""
    return re.sub(r"\s+", "", s).replace('"', "'")


def has(gs: str, code: str) -> bool:
    return norm(code) in norm(gs)


def const(gs: str, name: str) -> str:
    """The value given to NAME in a top-level `var` (also `var A = 1, NAME = [...];`), spacing free, or ""."""
    for m in re.finditer(r"^var\s[^\n]*?\b" + re.escape(name) + r"\s*=\s*", gs, re.M):
        depth, i = 0, m.end()
        while i < len(gs):
            c = gs[i]
            if c in "[({":
                depth += 1
            elif c in "])}":
                depth -= 1
            elif c in ",;" and depth == 0:
                break
            i += 1
        return gs[m.end():i].strip()
    return ""


def strings(value: str) -> list:
    """The quoted strings in a JS array literal."""
    return re.findall(r"['\"]([^'\"]*)['\"]", value)


def ops(gs: str) -> list:
    """The queue page's known ops: the array checked with .indexOf(op)."""
    m = re.search(r"\[([^\]]*)\]\s*\.indexOf\(op\)", gs)
    return strings(m.group(1)) if m else []


def block(gs: str, action: str) -> str:
    """The text of `if (p.action === 'action'...` up to the next action branch."""
    m = re.search(r"p\.action\s*===\s*['\"]" + re.escape(action) + r"['\"]", gs)
    if not m:
        return ""
    rest = gs[m.end():]
    n = re.search(r"p\.action\s*===\s*['\"]", rest)
    return gs[m.start():m.end() + (n.start() if n else len(rest))]
