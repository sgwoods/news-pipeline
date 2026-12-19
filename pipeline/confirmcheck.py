"""./np email confirm-check: proves the email confirmation flow works once it is shipped and deployed (12-16).

1. the site's confirm.html is published (callback name and fallback button present),
2. the deployed script answers the JSONP branch for an unknown token with ok:false (and refuses a bad callback),
3. the old direct confirm link still answers "Link not recognised",
4. --live: add the configured test address, wait for the click, remove it.
Nothing here confirms a real person; the tokens are syntactically valid but do not exist. No addresses are logged."""
from __future__ import annotations

import datetime as dt
import json
import re
import time
from pathlib import Path

NOTOKEN = "0" * 40


def _get(url: str) -> tuple:
    from . import netguard
    with netguard.client(timeout=30, follow_redirects=True) as c:
        r = c.get(url)
        return r.status_code, r.text


def run(root: Path, cfg: dict, live: bool = False, minutes: float = 10, http=None, sleep=time.sleep,
        log=print) -> int:
    from urllib.parse import quote
    from . import mailer, site
    http = http or _get
    res: list = []

    def rec(name: str, ok: bool, why: str):
        res.append((name, ok))
        log(f"{'PASS' if ok else 'FAIL'}  {name}: {why}")

    script = (cfg.get("email") or {}).get("script_url") or ""
    base = ((cfg.get("publish") or {}).get("site_url") or "").rstrip("/") + "/"
    if not script.startswith("https://script.google.com/") or base == "/":
        log("FAIL  setup: email.script_url and publish.site_url must be set")
        return _finish(root, [("setup", False)], live)
    try:
        code, body = http(base + "confirm.html")
        ok = code == 200 and "npConfirmed" in body and 'id="go"' in body
        rec("site confirm page", ok, f"HTTP {code}" + ("" if ok else "; page missing or not the new one (not published yet?)"))
    except Exception as e:  # noqa: BLE001
        rec("site confirm page", False, f"{type(e).__name__}: {e}"[:160])
    try:
        code, body = http(f"{script}?action=confirm&cb=npConfirmed&t={NOTOKEN}")
        m = re.fullmatch(r"\s*npConfirmed\((\{.*\})\);?\s*", body, re.S)
        ok = bool(m) and json.loads(m.group(1)).get("ok") is False
        rec("script JSONP, unknown token", ok, "ok:false, nothing changed" if ok else
            "no npConfirmed(...) answer with ok:false: is the new Code.gs deployed (deploy-mailer)?")
    except Exception as e:  # noqa: BLE001
        rec("script JSONP, unknown token", False, f"{type(e).__name__}: {e}"[:160])
    try:
        code, body = http(f"{script}?action=confirm&cb={quote('alert(1)//')}&t={NOTOKEN}")
        ok = not re.match(r"\s*[^{\s][^{]*\(", body) and "alert(1)(" not in body and not body.lstrip().startswith("alert")
        rec("script refuses a bad callback name", ok, "refused" if ok else "answered with the bad callback")
    except Exception as e:  # noqa: BLE001
        rec("script refuses a bad callback name", False, f"{type(e).__name__}: {e}"[:160])
    try:
        code, body = http(f"{script}?action=confirm&t={NOTOKEN}")
        ok = "Link not recognised" in body
        rec("script direct link, unknown token", ok, "Link not recognised page" if ok else f"HTTP {code}, unexpected page")
    except Exception as e:  # noqa: BLE001
        rec("script direct link, unknown token", False, f"{type(e).__name__}: {e}"[:160])

    if live:
        addr = ((cfg.get("email") or {}).get("confirm_test_address") or "").strip()
        if not addr:
            log("SKIP  live: set email.confirm_test_address in config.yaml to run the end-to-end check")
        else:
            try:
                mailer.add(cfg, addr, source="terminal")
                log(f"Sent a confirmation to the test address. Click the link in that inbox (waiting up to {minutes:g} min).")
                end = time.monotonic() + minutes * 60
                ok = False
                while time.monotonic() < end:
                    subs = mailer.subscribers(cfg).get("subscribers") or []
                    if any(str(x.get("email", "")).lower() == addr.lower() and x.get("status") == "active" for x in subs):
                        ok = True
                        break
                    sleep(15)
                rec("live end-to-end", ok, "the test address became active" if ok else "the test address did not confirm in time")
            except Exception as e:  # noqa: BLE001
                rec("live end-to-end", False, f"{type(e).__name__}: {e}"[:160])
            finally:
                try:
                    mailer.remove(cfg, addr)
                    log("Removed the test address.")
                except Exception:  # noqa: BLE001
                    log("Could not remove the test address: remove it by hand (./np email remove).")
    return _finish(root, res, live)


def _finish(root: Path, res: list, live: bool) -> int:
    bad = [n for n, ok in res if not ok]
    row = {"at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "live": live,
           "passed": len(res) - len(bad), "failed": bad}
    f = Path(root) / "data" / "state" / "email-confirm-check.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    with f.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row) + "\n")
    print(f"confirm-check: {row['passed']} passed, {len(bad)} failed" + (f" ({', '.join(bad)})" if bad else ""))
    return 1 if bad else 0
