"""Push the static site (site/) to a separate public GitHub repo served by GitHub Pages.

Keeps the public repo to a single commit (force-push), so old MP3s don't accumulate there.
The full history stays in this private working repo.
"""
from __future__ import annotations

import shutil
import subprocess
import re
from pathlib import Path


PREVIOUS_PUSH_TIMEOUT = 5 * 60   # the kept copy of the old site (12-24: this push hung 23 min with no timeout)
PUSH_TIMEOUT = 35 * 60        # a push still going after this is cut and retried (11-18); legitimate pushes took 12-15 min on hotel Wi-Fi (11-19/20)


def _run(args, cwd=None, check=True, timeout=None):
    """Run a command; on timeout kill its whole process group (12-24: after a hung `git push` was killed, orphaned
    `git remote-https` helpers kept the output pipe open and this process stayed blocked in poll() for good)."""
    import os
    import signal
    p = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as e:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            p.kill()
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass                                  # a helper that left the group: do not wait on its pipe
        raise RuntimeError(f"{' '.join(args)} timed out after {timeout}s") from e
    r = subprocess.CompletedProcess(args, p.returncode, out, err)
    if check and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args)} failed: {(r.stderr or r.stdout).strip()[:400]}")
    return r


def setup(root: Path, repo: str) -> str:
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI not found. Install it: brew install gh, then run: gh auth login")
    if _run(["gh", "auth", "status"], check=False).returncode != 0:
        raise RuntimeError("Not logged in to GitHub. Run: gh auth login")
    _run(["gh", "auth", "setup-git"], check=False)
    if _run(["gh", "repo", "view", repo], check=False).returncode != 0:
        _run(["gh", "repo", "create", repo, "--public", "--description",
              "Daily AI briefing for early-stage investors (machine analysis + Steven's take)"])
        msg = f"created public repo {repo}"
    else:
        msg = f"repo {repo} already exists"
    return msg


# A JWT, or a URL carrying a token or key, in anything about to go public (Stratechery Passport token, 2026-10-31).
CREDENTIAL = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.|[?&](?:amp;)?(?:access_?token|id_?token|auth_?token|api_?key|apikey|token)=", re.I)


def slack_terms(root: Path) -> list:
    """Slack channel names and ids from config.yaml: operational identifiers, never public (12-15: the private links
    channel and its id reached the releases page and the hub page through CHANGELOG)."""
    import yaml
    try:
        sl = (yaml.safe_load((root / "config.yaml").read_text("utf-8")) or {}).get("slack") or {}
    except (OSError, ValueError):
        return []
    out = {sl.get("channel"), (sl.get("post") or {}).get("channel"), (sl.get("post") or {}).get("channel_id")}
    for c in sl.get("channels") or []:
        if isinstance(c, dict):
            out |= {c.get("channel"), c.get("channel_id")}
    return sorted(str(t).lstrip("#") for t in out if t and len(str(t)) > 3)


def scan_site(root: Path, site: Path) -> list:
    """Everything about to go public, checked: private names, Steven's addresses, tracker/account links,
    and files that must never be published. -> problems (empty = clean)."""
    import re as _re
    from . import stages
    from .links import _MDLINK, personal, personal_addresses
    names = stages.private_names()
    problems = []
    href = _re.compile(r'(?:href|src)="(https?://[^"]+)"')
    from .mailassets import private_hashes                 # newsletter attachments and images stay private (12-15)
    stored = private_hashes(root)
    from .mailassets import private_urls                   # hotlinked images: never one from a forward (12-15)
    hot_private = private_urls(root)
    for p in site.rglob("*"):
        if not p.is_file():
            continue
        rel = str(p.relative_to(site))
        if stored and p.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".pptx", ".docx", ".xlsx",
                                            ".ppt", ".doc", ".xls", ".csv"):
            import hashlib
            if hashlib.sha256(p.read_bytes()).hexdigest() in stored:
                problems.append(f"{rel}: a private email attachment (data/assets) must never be published")
                continue
        if p.suffix.lower() in (".env", ".pem", ".key") or p.name in ("author-private.md", "feedback.json", "watchlist.yaml"):
            problems.append(f"{rel}: file must never be published")
            continue
        if p.suffix.lower() not in (".html", ".xml", ".txt", ".md", ".json", ".js", ".css"):
            continue
        t = p.read_text("utf-8", errors="replace")
        low = t.lower()
        for n in names:
            if _re.search(r"\b" + _re.escape(n) + r"\b", t):
                problems.append(f"{rel}: private name")
                break
        for term in slack_terms(root):
            if _re.search(r"(?<![\w-])#?" + _re.escape(term) + r"(?![\w-])", t):
                problems.append(f"{rel}: a Slack channel name or id")
                break
        from .links import DISCLOSURE_FLAG
        if p.suffix.lower() in (".html", ".xml", ".txt", ".md") and DISCLOSURE_FLAG.search(t):
            problems.append(f"{rel}: board-seat / conflict disclosure (never public)")
        if CREDENTIAL.search(t):
            problems.append(f"{rel}: a credential (token, key or signed link) in the text")
        for a in personal_addresses({}):
            if "@" in a and a in low:
                problems.append(f"{rel}: Steven's address")
                break
        if hot_private and any(u.replace("&amp;", "&") in hot_private for u in _re.findall(r'src="(https?://[^"]+)"', t)):
            problems.append(f"{rel}: an image from a forwarded or shared email (private) is shown")
        for u in href.findall(t) + [u for _, u in _MDLINK.findall(t)]:
            if personal(u.replace("&amp;", "&"), {}):
                problems.append(f"{rel}: personal/tracker link {u[:60]}")
                break
    return problems


def push(root: Path, site: Path, repo: str, message: str, cfg: dict | None = None, staging_site: bool = False) -> str:
    """Publish SITE to REPO. From a staging checkout only the staging site may be published (staging_site=True and
    REPO = publish.staging_repo), never the production site; production never publishes to the staging repo."""
    from .env import staging
    from .release import require
    srepo = ((cfg or {}).get("publish") or {}).get("staging_repo") or "sgwoods/ai-briefing-staging"
    if staging(root) and (not staging_site or repo != srepo):
        raise RuntimeError(f"staging can publish only the development preview ({srepo}), not {repo}")
    if staging_site and (not staging(root) or repo == ((cfg or {}).get("publish") or {}).get("repo")):
        raise RuntimeError("the development preview is published only from the dev checkout, to its own repo")
    require(root, cfg or {}, "site publish", staging_ok=staging_site)
    bad = scan_site(root, site)
    if bad:
        raise RuntimeError("privacy scan of the site failed, nothing published: " + "; ".join(bad[:8]))
    pub = root / ".publish"
    if not (pub / ".git").exists():
        pub.mkdir(exist_ok=True)
        _run(["git", "init", "-q", "-b", "main"], cwd=pub)
        _run(["git", "remote", "add", "origin", f"https://github.com/{repo}.git"], cwd=pub)
    if not staging_site:                             # shipped editions don't break (pipeline/shipped.py)
        from . import shipped
        days = int(((cfg or {}).get("publish") or {}).get("audio_days", 30))
        if not shipped.load(root):
            shipped.backfill(root, live=pub)
        carried = shipped.carry_audio(root, site, pub, days)
        problems = shipped.guard(root, site, pub, days)
        if problems:
            raise RuntimeError("publish guard: this would break something readers already have, nothing published: "
                               + "; ".join(problems[:8]))
        if carried:
            print(f"kept {len(carried)} shipped MP3(s) from the live site: {', '.join(carried[:4])}")
        if _run(["git", "rev-parse", "-q", "--verify", "refs/heads/main"], cwd=pub, check=False).returncode == 0:
            _run(["git", "branch", "-f", "previous", "main"], cwd=pub)   # the live site, kept for ./np publish restore
    for p in pub.iterdir():
        if p.name != ".git":
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    for p in site.iterdir():
        dest = pub / p.name
        shutil.copytree(p, dest) if p.is_dir() else shutil.copy2(p, dest)
    _run(["git", "checkout", "-q", "--orphan", "publish-tmp"], cwd=pub)
    _run(["git", "add", "-A"], cwd=pub)
    from .owner import get as owner
    o = owner()
    _run(["git", "-c", f"user.name={o['name']}", "-c", f"user.email={o['account'] or 'briefing@localhost'}",
          "commit", "-q", "-m", message], cwd=pub)
    _run(["git", "branch", "-D", "main"], cwd=pub, check=False)
    _run(["git", "branch", "-m", "main"], cwd=pub)
    # One huge buffered POST (http.postBuffer=500 MB) is what GitHub answers with HTTP 408 on a slow uplink:
    # push in the default chunked mode instead; a push that stalls fails after 60 s below 1 KB/s rather than
    # hanging the morning run; the retry also falls back to HTTP/1.1.
    _run(["git", "config", "--unset-all", "http.postBuffer"], cwd=pub, check=False)
    stall = ["-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=60"]
    try:
        _run(["git", *stall, "push", "-q", "-f", "origin", "main"], cwd=pub, timeout=PUSH_TIMEOUT)
    except Exception:  # noqa: BLE001 - one retry after a pause, over HTTP/1.1
        import time
        time.sleep(30)
        _run(["git", *stall, "-c", "http.version=HTTP/1.1", "push", "-q", "-f", "origin", "main"], cwd=pub,
             timeout=PUSH_TIMEOUT)
    if not staging_site and _run(["git", "rev-parse", "-q", "--verify", "refs/heads/previous"], cwd=pub,
                                 check=False).returncode == 0:
        try:                                     # 12-24: no timeout here hung the publish for 23 min
            _run(["git", *stall, "push", "-q", "-f", "origin", "previous"], cwd=pub, check=False, timeout=PREVIOUS_PUSH_TIMEOUT)
        except RuntimeError as e:                # the old site copy is a nice-to-have: never holds the publish
            print(f"previous-site push skipped: {e}"[:200])
    # Enable Pages once (ignored if already on).
    if shutil.which("gh"):
        _run(["gh", "api", "-X", "POST", f"repos/{repo}/pages", "-f", "source[branch]=main", "-f", "source[path]=/"],
             check=False)
    owner, name = repo.split("/", 1)
    return f"https://{owner.lower()}.github.io/{name}/"


def restore(root: Path, cfg: dict | None = None) -> str:
    """Put the previous live site back (the one before the last publish): ./np publish restore."""
    from .env import staging
    if staging(root):
        raise RuntimeError("restore runs in production only")
    pub = root / ".publish"
    if _run(["git", "rev-parse", "-q", "--verify", "refs/heads/previous"], cwd=pub, check=False).returncode:
        raise RuntimeError("no previous site kept yet (it is kept from the next publish on)")
    _run(["git", "push", "-q", "-f", "origin", "previous:main"], cwd=pub, timeout=PUSH_TIMEOUT)
    _run(["git", "checkout", "-q", "-B", "main", "previous"], cwd=pub)
    return "previous site restored: " + _run(["git", "log", "-1", "--format=%h %s"], cwd=pub).stdout.strip()


# ---------- private backup of this working repo ----------

def backup_setup(root: Path, repo: str) -> str:
    """Create a PRIVATE GitHub repo for this checkout (code + archive) and push to it."""
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI not found. Install it: brew install gh, then run: gh auth login")
    if _run(["gh", "auth", "status"], check=False).returncode != 0:
        raise RuntimeError("Not logged in to GitHub. Run: gh auth login")
    _run(["gh", "auth", "setup-git"], check=False)
    view = _run(["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"], check=False)
    if view.returncode == 0 and view.stdout.strip().upper() != "PRIVATE":
        raise RuntimeError(f"{repo} exists and is {view.stdout.strip()}: refusing to push the archive (full article text) to it")
    if view.returncode != 0:
        _run(["gh", "repo", "create", repo, "--private", "--description", "news-pipeline working repo (private)"])
    remotes = _run(["git", "remote"], cwd=root).stdout.split()
    url = f"https://github.com/{repo}.git"
    _run(["git", "remote", "set-url" if "origin" in remotes else "add", "origin", url], cwd=root)
    _run(["git", "push", "-q", "-u", "origin", "main"], cwd=root, timeout=PUSH_TIMEOUT)
    return f"private backup ready: {repo} (pushed main)"


def backup_push(root: Path, cfg: dict | None = None) -> str:
    from .release import require
    require(root, cfg or {}, "backup push")
    if "origin" not in _run(["git", "remote"], cwd=root).stdout.split():
        raise RuntimeError("no 'origin' remote yet: run ./np backup setup")
    url = _run(["git", "remote", "get-url", "origin"], cwd=root).stdout.strip()
    repo = url.removeprefix("https://github.com/").removesuffix(".git")
    view = _run(["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"], check=False) \
        if shutil.which("gh") else None
    if not view or view.returncode != 0 or view.stdout.strip().upper() != "PRIVATE":
        raise RuntimeError(f"refusing to push: could not confirm {repo} is PRIVATE (the archive, reader replies and the "
                           "private people list are in this repo)")
    _run(["git", "push", "-q", "--follow-tags", "origin", "main"], cwd=root, timeout=PUSH_TIMEOUT)     # release tags go with it
    return "pushed to origin"


def backup_dev(root: Path, cfg: dict | None = None) -> str:
    """Unshipped work off the Mac (Steven, 12-15: "should we be pushing dev etc to persistent off-mac storage"; "yes
    build the nightly backup"): every local branch but main (dev and the code threads' topic branches, which share
    this repository's objects) goes to the PRIVATE remote as backup/<branch>. Run from production only: the release
    gate refuses it in a staging checkout, and backup/* refs never ship, publish or deploy anything."""
    from .release import require
    require(root, cfg or {}, "backup dev")
    url = _run(["git", "remote", "get-url", "origin"], cwd=root, check=False).stdout.strip()
    if not url:
        raise RuntimeError("no 'origin' remote yet: run ./np backup setup")
    repo = url.removeprefix("https://github.com/").removesuffix(".git")
    view = _run(["gh", "repo", "view", repo, "--json", "visibility", "-q", ".visibility"], check=False) \
        if shutil.which("gh") else None
    if not view or view.returncode != 0 or view.stdout.strip().upper() != "PRIVATE":
        raise RuntimeError(f"refusing to back up: could not confirm {repo} is PRIVATE")
    names = [b for b in _run(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/"], cwd=root).stdout.split()
             if b != "main" and not b.startswith("backup/")]
    if not names:
        return "no unshipped branches to back up"
    _run(["git", "push", "-q", "--force", "origin", *[f"{b}:refs/heads/backup/{b}" for b in names]], cwd=root,
         timeout=PUSH_TIMEOUT)
    return f"backed up {len(names)} branch(es) as backup/*: {', '.join(names)}"


# ---------- wait for GitHub Pages before emailing ----------

def pages_build(repo: str, run=None) -> dict:
    """GitHub Pages' latest build for REPO, through the signed-in gh: {"status": built|building|queued|errored|
    unknown, "error": str}. "unknown" when gh is missing or the call fails (never raises)."""
    import json as _json
    import shutil
    run = run or subprocess.run
    if not repo or not shutil.which("gh"):
        return {"status": "unknown", "error": "gh not available"}
    try:
        r = run(["gh", "api", f"repos/{repo}/pages/builds/latest"], capture_output=True, text=True, timeout=30)
        if r.returncode:
            return {"status": "unknown", "error": (r.stderr or r.stdout).strip()[:200]}
        d = _json.loads(r.stdout or "{}")
        return {"status": str(d.get("status") or "unknown"), "error": str(((d.get("error") or {}).get("message")) or ""),
                "commit": str(d.get("commit") or "")[:7]}
    except Exception as e:  # noqa: BLE001
        return {"status": "unknown", "error": f"{type(e).__name__}: {e}"[:200]}


def request_pages_build(repo: str, run=None) -> bool:
    """Ask GitHub Pages to build the current commit again (what fixed the 2026-11-09 'Page build failed.')."""
    import shutil
    run = run or subprocess.run
    if not repo or not shutil.which("gh"):
        return False
    try:
        r = run(["gh", "api", "-X", "POST", f"repos/{repo}/pages/builds"], capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def wait_live(cfg: dict, day: str, timeout: int = 300, every: int = 10, log=print, client=None, sleep=None,
              run=None, audio: bool = True) -> bool:
    """After a push, GitHub Pages takes a few seconds to minutes to serve the new pages. Poll today's page (and its
    deep dive, if there is one) until both answer with today's content, so the email's links work when it lands
    (Steven, 2026-10-19). -> True when live; False after `timeout` seconds.
    2026-11-09: the build itself can fail ("Page build failed.", nothing wrong with the content) and the site then
    serves yesterday for hours. On timeout the Pages build is looked up through gh: errored -> one rebuild is
    requested and the wait starts over (once); building/queued -> wait one more round. The caller holds the email
    when this returns False."""
    import time
    site = ((cfg.get("publish") or {}).get("site_url") or "").rstrip("/")
    if not site or not day:
        return True
    sleep = sleep or time.sleep
    urls = [f"{site}/{day}/index.html"]
    from pathlib import Path as _P
    root = _P(__file__).resolve().parent.parent
    if (root / "briefings" / "deepdives" / f"{day}.md").exists():
        urls.append(f"{site}/{day}/deep-dive/index.html")
    if (root / "briefings" / f"{day}.mp3").exists() and audio:   # 11-14: the listen check read a feed that didn't carry
        urls.append(f"{site}/podcast.xml")                        # today's episode yet; wait for the feed and the MP3 too
        urls.append(f"{site}/audio/{day}.mp3")
    if client is None:
        from .netguard import client as guarded
        client = guarded(follow_redirects=True, timeout=15, headers={"Cache-Control": "no-cache"})
    waited, pending = 0, list(urls)
    rebuilt = extended = False
    while True:
        still = []
        for u in pending:
            try:
                r = client.get(f"{u}?v={int(time.time())}")
                served = r.status_code == 200 and (u.endswith(".mp3") or day in r.text)
                if not served:
                    still.append(u)
            except Exception:  # noqa: BLE001
                still.append(u)
        pending = still
        if not pending:
            log(f"Site live after {waited}s: {', '.join(urls)}")
            return True
        if waited >= timeout:
            repo = (cfg.get("publish") or {}).get("repo", "")
            b = pages_build(repo, run)
            if b["status"] == "errored" and not rebuilt:
                rebuilt = request_pages_build(repo, run)
                log(f"Site not live after {waited}s: Pages build errored ({b.get('error') or 'no message'}); "
                    f"{'rebuild requested, waiting again' if rebuilt else 'rebuild request failed'}")
                if rebuilt:
                    waited = 0
                    continue
            elif b["status"] in ("building", "queued") and not extended:
                extended = True
                log(f"Site not live after {waited}s: Pages still {b['status']}; waiting one more round")
                waited = 0
                continue
            log(f"Site not live after {waited}s ({', '.join(pending)}); Pages build: {b['status']}"
                + (f" ({b['error']})" if b.get("error") else ""))
            return False
        sleep(every)
        waited += every
