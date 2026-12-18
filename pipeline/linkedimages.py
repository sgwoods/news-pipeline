"""Linked images of the newsletter emails: the charts newsletters show as remote <img>, fetched and kept as assets.

Steven, 12-15: "yes" to fetching linked newsletter images. A read-only review of 32 newsletters found no attached
charts: every chart is a remote <img> (substackcdn.com, media.beehiiv.com, storage.ghost.io, images.tldr.tech ...),
beside many more logos, icons and tracking pixels. So, for each listed newsletter issue the reader keeps
(pipeline/mailsource.py):

  1. every <img> in the HTML is collected with its src, alt, declared width/height and nearby context (a figcaption,
     else the nearest heading or paragraph before it; mailassets.image_context's rule);
  2. obvious pixels, spacers, logos, avatars, social icons and badges are dropped before anything is fetched
     (declared size, tracker hosts and paths, file and alt words), and so is any URL whose query carries a recipient
     id (an email address, the owner's account, a subscriber or token parameter): fetching it would identify Steven;
  3. known tracking query parameters are stripped (textutil.clean_url), then the rest are fetched through the
     network guard (netguard.client: public addresses only, each redirect hop checked), with a byte cap per image,
     at most `max_per_email` per issue and `max_mb_per_run` per run;
  4. only real raster images (PNG, JPEG, WebP, GIF, by their magic bytes; never SVG) over mailassets' size floor are
     kept, through mailassets.Store with `origin: "linked"` and `src_url` (the cleaned URL), deduped by sha256.

The trade-off Steven accepted: loading an image tells the sender it was loaded. Forwards, shared material, unlisted
senders and anything marked not for redistribution never get their images fetched. Fetched bytes are data: never
decoded, rendered or executed here (the size comes from the header).

    email_sources.linked_images: {enabled, max_per_email, max_mb_per_run, max_mb_per_image, timeout}
"""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlparse

DEFAULTS = {"enabled": True, "max_per_email": 6, "max_mb_per_run": 40, "max_mb_per_image": 8, "max_fetch_per_run": 80,
            "timeout": 10}
TINY_PX = 40                         # a declared width or height at or under this: a pixel, a spacer or an icon
TRACKER_HOST = re.compile(r"(?:^|\.)(?:list-manage\.com|ct\.sendgrid\.net|sendgrid\.net|mailtrack\.io|mixmax\.com|"
                          r"emltrk\.com|mailgun\.org|email\.mg\.|google-analytics\.com|doubleclick\.net|"
                          r"pixel\.[a-z0-9-]+\.[a-z]+|open\.[a-z0-9-]+\.[a-z]+|track(?:ing)?\.[a-z0-9-]+\.[a-z]+|"
                          r"beacon\.[a-z0-9-]+\.[a-z]+|links\.[a-z0-9-]+\.[a-z]+|click\.[a-z0-9-]+\.[a-z]+|"
                          r"hubspotlinks\.com|hs-analytics\.net|convertkit-mail\d*\.com|klaviyomail\.com|"
                          r"mailchimpapp\.com|e2ma\.net|rs6\.net|mjt\.lu)$", re.I)
TRACKER_PATH = re.compile(r"(?:^|[/_.-])(?:open|opens|track|tracking|pixel|beacon|wf/open|o\.gif|e/o|blank|spacer|"
                          r"transparent|1x1)(?:[/_.?-]|\.(?:gif|png)|$)", re.I)
LOGO_WORDS = re.compile(r"(?:^|[/_.\s-])(?:logo|logos|avatar|avatars|profile[_-]?(?:pic|photo|image)|favicon|icon|icons|"
                        r"emoji|badge|badges|app[_-]?store|google[_-]?play|signature|wordmark|masthead|header[_-]?image|"
                        r"button|btn|sponsor|advert|ad[_-]?banner|social)(?:[/_.\s-]|\d|$)", re.I)
SOCIAL_ALT = re.compile(r"^(?:twitter|x|linkedin|facebook|instagram|youtube|tiktok|threads|bluesky|mastodon|reddit|"
                        r"spotify|apple podcasts?|rss|email|share|like|comment|restack|subscribe|follow(?: us)?|"
                        r"download on the app store|get it on google play)$", re.I)
SOCIAL_HOST = re.compile(r"(?:^|\.)(?:twimg\.com|fbcdn\.net|licdn\.com|gravatar\.com)$", re.I)
SUBSTACK_AVATAR = re.compile(r"/w_(?:\d{1,2}|1[0-1]\d),h_(?:\d{1,2}|1[0-1]\d),c_fill", re.I)   # substackcdn avatars
RECIPIENT_PARAM = re.compile(r"^(?:e|email|mail|to|recipient|rcpt|uid|user|user_id|userid|sid|subscriber[_a-z]*|"
                             r"sub_id|token|t|hash|mc_eid|ck_subscriber_id|_hsenc|_hsmi|vero_id|lid|eid|rid)$", re.I)
EMAIL_LIKE = re.compile(r"[A-Za-z0-9._%+-]+(?:@|%40)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
         (b"GIF89a", "image/gif"))


def lcfg(cfg_m: dict) -> dict:
    """email_sources.linked_images merged over the defaults (cfg_m is mailsource.mcfg's)."""
    return {**DEFAULTS, **((cfg_m or {}).get("linked_images") or {})}


def _attr(tag: str, name: str) -> str:
    m = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.I)
    if not m:
        return ""
    import html as htmllib
    return htmllib.unescape(m.group(1) if m.group(1) is not None else m.group(2) if m.group(2) is not None else m.group(3))


def _px(v: str) -> int:
    m = re.match(r"\s*(\d{1,5})(?:\.\d+)?\s*(?:px)?\s*$", v or "")
    return int(m.group(1)) if m else 0


def _style_px(style: str, prop: str) -> int:
    m = re.search(rf"(?:^|;)\s*{prop}\s*:\s*(\d{{1,5}})(?:\.\d+)?px", style or "", re.I)
    return int(m.group(1)) if m else 0


def images(html: str) -> list:
    """Every remote <img> in the email's HTML -> [{"src", "alt", "width", "height", "context"}], in order, one per
    src. Width and height are as declared (attribute or inline style), 0 when not given. Data only."""
    from .mailassets import _plain
    out, seen = [], set()
    for m in re.finditer(r"<img\b[^>]*>", html or "", re.I):
        tag = m.group(0)
        src = _attr(tag, "src").strip()
        if not src.lower().startswith(("http://", "https://")) or src in seen:
            continue
        seen.add(src)
        style = _attr(tag, "style")
        w = _px(_attr(tag, "width")) or _style_px(style, "width")
        h = _px(_attr(tag, "height")) or _style_px(style, "height")
        alt = " ".join(_attr(tag, "alt").split())[:300]
        ctx = ""
        after = html[m.end(): m.end() + 1500]
        fc = re.search(r"<figcaption\b[^>]*>(.*?)</figcaption>", after, re.I | re.S)
        if fc and "<img" not in after[: fc.start()].lower():
            ctx = _plain(fc.group(1))
        if not ctx:
            before = html[max(0, m.start() - 4000): m.start()]
            blocks = list(re.finditer(r"<(h[1-6]|p|td|div)\b[^>]*>((?:(?!<(?:h[1-6]|p|td|div)\b).)*?)</\1>", before,
                                      re.I | re.S))
            for b in reversed(blocks):
                t = _plain(b.group(2))
                if len(t) >= 3:
                    ctx = t
                    break
        out.append({"src": src, "alt": alt, "width": w, "height": h, "context": ctx})
    return out


def recipient_id(url: str, cfg: dict | None = None) -> bool:
    """The URL carries something that identifies the reader: an email address anywhere, the owner's own addresses,
    or a subscriber / token parameter with a value. Such a URL is never fetched."""
    u = url or ""
    if EMAIL_LIKE.search(unquote(u)):
        return True
    try:
        from .links import personal_addresses
        low = u.lower()
        if any(a in low for a in personal_addresses(cfg or {}) if "@" in a or "%40" in a):
            return True
    except Exception:  # noqa: BLE001 - owner.yaml missing: the generic checks still apply
        pass
    return any(RECIPIENT_PARAM.match(k) and v for k, v in parse_qsl(urlparse(u).query, keep_blank_values=True))


def skip_reason(img: dict, cfg: dict | None = None, min_px: int = 120) -> str:
    """Why this image is not worth fetching ('' = fetch it): a pixel, a tracker, a logo, an icon, a recipient id."""
    src = img.get("src") or ""
    u = urlparse(src)
    host, path = (u.hostname or "").lower(), unquote(u.path or "")
    w, h = int(img.get("width") or 0), int(img.get("height") or 0)
    alt = (img.get("alt") or "").strip()
    if u.scheme not in ("http", "https") or not host:
        return "not remote"
    if recipient_id(src, cfg):
        return "recipient id"
    from .links import is_tracker
    if is_tracker(src) or TRACKER_HOST.search(host) or TRACKER_PATH.search(path):
        return "tracker"
    if (w and w <= TINY_PX) or (h and h <= TINY_PX):
        return "pixel or icon"
    if (w and w < min_px) or (h and h < min_px):
        return "too small"
    if SOCIAL_HOST.search(host) or SOCIAL_ALT.match(alt):
        return "social icon"
    short_alt = len(alt.split()) <= 3                 # "Example logo"; never a chart's long description
    if LOGO_WORDS.search(path) or (short_alt and LOGO_WORDS.search(" " + alt + " ")) or SUBSTACK_AVATAR.search(src):
        return "logo or icon"
    if path.lower().endswith((".svg", ".ico")):
        return "not a raster image"
    return ""


def clean(src: str) -> str:
    """Known tracking parameters (utm_*, mc_*, _bhlid ...) stripped; the rest of the URL as published."""
    from .textutil import clean_url
    try:
        out = clean_url(src)
    except ValueError:
        return src
    return out or src


def sniff(data: bytes) -> str:
    """The raster type from the magic bytes, or '' (SVG, HTML, anything else)."""
    for magic, mime in MAGIC:
        if data.startswith(magic):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return ""


def get(client, url: str, cap: int) -> tuple:
    """(status, bytes) through the guarded client, reading at most CAP bytes (None when over the cap)."""
    with client.stream("GET", url) as r:
        if r.status_code != 200:
            return r.status_code, b""
        ctype = (r.headers.get("content-type") or "").lower()
        if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
            return -1, b""
        if "svg" in ctype:
            return -1, b""
        try:
            if int(r.headers.get("content-length") or 0) > cap:
                return 200, None
        except ValueError:
            pass
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf += chunk
            if len(buf) > cap:
                return 200, None
        return 200, bytes(buf)


def eligible(item: dict) -> str:
    """'' when this item's images may be fetched, else why not: only listed newsletters, never forwards, shared
    material or unlisted senders (their images are private material, and fetching them would tell the sender)."""
    flags = set(item.get("flags") or [])
    person = str(item.get("person") or "")
    if item.get("forwarded") or "FORWARDED" in flags or person == "Forwarded by Steven" or person.endswith("(forwarded)"):
        return "forward"
    if "SHARED" in flags or person.startswith("Shared by") or person.endswith("(shared)"):
        return "shared"
    if item.get("unlisted"):
        return "unlisted"
    return ""


class Fetcher:
    """Fetches the linked images of kept newsletter issues into the asset store, within the run's limits."""

    def __init__(self, store, cfg_m: dict, client=None, cfg: dict | None = None, log=None, budget=None):
        self.store, self.cfg_m, self.cfg = store, cfg_m, cfg or {"email_sources": cfg_m}
        self.l = lcfg(cfg_m)
        self.log = log or (lambda *_: None)
        self.budget = budget
        self._client, self._own = client, client is None
        self.max_run = float(self.l["max_mb_per_run"]) * 1024 * 1024
        self.cap = int(float(self.l["max_mb_per_image"]) * 1024 * 1024)
        from .mailassets import acfg
        a = acfg(cfg_m)
        self.min_px, self.min_bytes = int(a["min_image_px"]), int(a["min_image_bytes"])
        from .mailassets import read_index
        self.known = {r.get("src_url") for r in read_index(store.root) if r.get("src_url")}
        self.stats = {"emails": 0, "found": 0, "fetched": 0, "kept": 0, "bytes": 0, "skipped": {}}

    def _skip(self, why: str, k: int = 1) -> None:
        self.stats["skipped"][why] = self.stats["skipped"].get(why, 0) + k

    def client(self):
        if self._client is None:
            from . import netguard
            ua = ((self.cfg.get("fetch") or {}).get("user_agent")) or "news-pipeline/0.1"
            self._client = netguard.client(follow_redirects=True, timeout=float(self.l["timeout"]),
                                           headers={"User-Agent": ua, "Accept": "image/png,image/jpeg,image/webp,image/gif"})
        return self._client

    def close(self) -> None:
        if self._own and self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001
                pass
            self._client = None

    def add(self, item: dict, html: str) -> dict:
        """Fetch and store the worth-keeping linked images of one kept issue. Never raises."""
        try:
            return self._add(item, html)
        except Exception as e:  # noqa: BLE001 - untrusted HTML or a network failure never loses the run
            self.log(f"  linked images: skipped an issue ({type(e).__name__})")
            self._skip("error")
            return self.stats

    def _add(self, item: dict, html: str) -> dict:
        if not self.l.get("enabled", True):
            return self.stats
        why = eligible(item)
        if why:
            self._skip(why)
            return self.stats
        from .mailassets import restricted
        if restricted(item.get("text") or ""):
            self._skip("restricted")
            return self.stats
        imgs = images(html)
        if not imgs:
            return self.stats
        self.stats["emails"] += 1
        parts, n = [], 0
        for img in imgs:
            r = skip_reason(img, self.cfg, self.min_px)
            if r:
                self._skip(r)
                continue
            self.stats["found"] += 1
            src = clean(img["src"])
            if recipient_id(src, self.cfg):
                self._skip("recipient id")
                continue
            if src in self.known:
                self._skip("already stored")
                continue
            if n >= int(self.l["max_per_email"]):
                self._skip("email cap")
                continue
            if self.stats["fetched"] >= int(self.l["max_fetch_per_run"]) or self.stats["bytes"] >= self.max_run:
                self._skip("run cap")
                continue
            if self.budget is not None and self.budget.spent():
                self._skip("fetch budget")
                continue
            n += 1
            self.stats["fetched"] += 1
            try:
                status, data = get(self.client(), src, self.cap)
            except Exception as e:  # noqa: BLE001 - blocked (netguard), timeout, refused: just not kept
                self._skip("blocked" if type(e).__name__ in ("BlockedURL", "DNSError") else "fetch failed")
                continue
            if data is None:
                self._skip("over the byte cap")
                continue
            if status != 200 or not data:
                self._skip("not an image" if status == -1 else "fetch failed")
                continue
            mime = sniff(data)
            if not mime:
                self._skip("not a raster image")
                continue
            from .mailassets import image_size, safe_name
            w, h = image_size(data)
            if len(data) < self.min_bytes or (w and h and min(w, h) < self.min_px):
                self._skip("tiny image")
                continue
            if self.stats["bytes"] + len(data) > self.max_run:
                self._skip("run cap")
                continue
            import hashlib
            self.stats["bytes"] += len(data)
            self.known.add(src)
            name = urlparse(src).path.rsplit("/", 1)[-1] or f"linked-{n}"
            from .mailassets import scrub_text
            parts.append({"n": 100 + n, "filename": unquote(name)[:200], "safe": safe_name(unquote(name), mime, 100 + n),
                          "mime": mime, "kind": "image", "inline": False, "data": data,
                          "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "width": w, "height": h,
                          "pages": 0, "text": "", "alt": scrub_text(img["alt"], self.cfg_m)[:300],
                          "context": scrub_text(img["context"], self.cfg_m)[:300],
                          "origin": "linked", "src_url": src})
        if parts:
            before = self.store.stats["saved"] + self.store.stats["linked"]
            self.store.save_parts(item, parts)
            self.stats["kept"] += self.store.stats["saved"] + self.store.stats["linked"] - before
        return self.stats

    def summary(self) -> str:
        s = self.stats
        sk = ", ".join(f"{k} {v}" for k, v in sorted(s["skipped"].items()))
        return (f"{s['kept']} kept of {s['fetched']} fetched ({s['bytes'] / 1048576:.1f} MB) from {s['emails']} "
                f"issue(s)" + (f"; skipped: {sk}" if sk else ""))


def from_raw(fetcher: Fetcher, item: dict, raw: bytes) -> dict:
    """The kept issue's HTML from its raw RFC822 bytes, then Fetcher.add. Never raises."""
    try:
        import email
        from .mailsource import _body
        html, _ = _body(email.message_from_bytes(raw))
    except Exception:  # noqa: BLE001
        return fetcher.stats
    return fetcher.add(item, html or "")


def count_candidates(item: dict, raw: bytes, cfg: dict | None = None) -> int:
    """How many of an issue's linked images would be fetched (the backfill's dry run): eligibility, pixel, logo and
    recipient-id filters only; nothing is fetched. Never raises."""
    try:
        if eligible(item):
            return 0
        from .mailassets import restricted
        if restricted(item.get("text") or ""):
            return 0
        import email
        from .mailsource import _body
        html, _ = _body(email.message_from_bytes(raw))
        n = 0
        for img in images(html or ""):
            if skip_reason(img, cfg) or recipient_id(clean(img["src"]), cfg):
                continue
            n += 1
        return n
    except Exception:  # noqa: BLE001
        return 0
