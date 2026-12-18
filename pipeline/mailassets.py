"""Attachments and inline images of the newsletter emails: kept in a private store, PDF and deck text joins the item.

Steven, 12-15: reports and charts sent to the briefing addresses carry a lot of the information, so they are kept,
not dropped. For every email the newsletter reader keeps (pipeline/mailsource.py), each attachment and each inline
image is saved under

    data/assets/<day>/<item_id>/<n>-<safe filename>        (the file, once per content hash)
    data/assets/<day>/<item_id>/<n>-<safe filename>.txt    (full extracted text, PDFs and office decks)
    data/assets/index.jsonl                                 (one line per asset and item that carries it)

and the text of PDFs (and of pptx/docx files) is appended to the item under "Attached: <file> (N pages)", capped, so
the filter and the summaries see it. Images keep their alt text and the nearby caption or heading from the HTML
(no vision model yet: `caption` is empty and `described` false, for a later local pass).

Everything here is untrusted data: nothing is executed or rendered (images are only measured from their headers;
SVG, HTML, archives and executables are never kept), filenames are sanitised, sizes are capped per file, per message
and per run. The same privacy rules as the email body apply to extracted text: the owner's addresses are scrubbed,
private network names replaced, and an attachment marked not for redistribution is withheld (text and file).
data/assets is private: the code export never includes data/ (export.NEVER) and the site scan refuses any published
file whose hash is in this store (publish.scan_site).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import struct
import unicodedata
import zipfile
from pathlib import Path

STORE = "data/assets"
INDEX = "data/assets/index.jsonl"
DEFAULTS = {"enabled": True, "max_mb_per_file": 25, "max_mb_per_message": 40, "max_mb_per_run": 150,
            "keep_images": True, "min_image_px": 120, "min_image_bytes": 5000, "max_attach_chars": 40000,
            "max_pdf_pages": 150}
PDF_MIMES = {"application/pdf", "application/x-pdf"}
IMAGE_MIMES = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/gif": ".gif",
               "image/webp": ".webp"}                   # never image/svg+xml: it can carry script
OFFICE_MIMES = {
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt", "application/msword": ".doc", "application/vnd.ms-excel": ".xls"}
OTHER_MIMES = {"text/csv": ".csv"}
_BY_EXT = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
           ".gif": "image/gif", ".webp": "image/webp", ".csv": "text/csv",
           **{v: k for k, v in OFFICE_MIMES.items()}}
_TEXT_CACHE: dict = {}                                  # sha256 -> (text, pages): parse_message runs twice sometimes


def acfg(cfg_m: dict) -> dict:
    """email_sources.attachments merged over the defaults (cfg_m is mailsource.mcfg's)."""
    return {**DEFAULTS, **((cfg_m or {}).get("attachments") or {})}


def kind_of(mime: str) -> str:
    if mime in PDF_MIMES:
        return "pdf"
    if mime in IMAGE_MIMES:
        return "image"
    if mime in OFFICE_MIMES:
        return "office"
    if mime in OTHER_MIMES:
        return "other"
    return ""


def safe_name(name: str, mime: str = "", n: int = 0) -> str:
    """A filename that can't escape its folder or hide its type: base name only, [A-Za-z0-9._-], no leading dots,
    at most 80 characters, with the extension its type implies."""
    s = unicodedata.normalize("NFKC", str(name or ""))
    s = re.split(r"[/\\]", s)[-1]
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._-")
    s = re.sub(r"\.{2,}", ".", s)
    ext = {**IMAGE_MIMES, **OFFICE_MIMES, **OTHER_MIMES, "application/pdf": ".pdf", "application/x-pdf": ".pdf"}.get(mime, "")
    stem, dot, e = s.rpartition(".")
    if not dot:
        stem, e = s, ""
    stem = (stem or f"attachment-{n}")[:70].strip("._-") or f"attachment-{n}"
    e = ("." + e.lower()) if e else ""
    if ext and e != ext and not (ext == ".jpg" and e == ".jpeg"):
        e = ext
    return (stem + e)[:80]


# ---------- images: measured from the header, never decoded ----------

def image_size(data: bytes) -> tuple:
    """(width, height) from a PNG, GIF, JPEG or WebP header, or (0, 0). The image is never decoded or rendered."""
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            return struct.unpack(">II", data[16:24])
        if data[:6] in (b"GIF87a", b"GIF89a") and len(data) >= 10:
            return struct.unpack("<HH", data[6:10])
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP" and len(data) >= 30:
            fourcc = data[12:16]
            if fourcc == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
            if fourcc == b"VP8L":
                b = data[21:25]
                return 1 + (((b[1] & 0x3F) << 8) | b[0]), 1 + (((b[3] & 0xF) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
            if fourcc == b"VP8X":
                return 1 + int.from_bytes(data[24:27], "little"), 1 + int.from_bytes(data[27:30], "little")
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data) and i < 2_000_000:
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    i += 2
                    continue
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return w, h
                i += 2 + seg
    except (struct.error, IndexError):
        pass
    return 0, 0


def _plain(html: str, cap: int = 300) -> str:
    from .textutil import html_to_text
    return " ".join(html_to_text(html or "").split())[:cap]


def image_context(html: str) -> dict:
    """{content-id: {"alt", "context"}} for each <img src="cid:..."> in the email's HTML: the alt text, and the nearest
    caption-like text (a figcaption after it, else the closest preceding heading or paragraph), capped. Data only."""
    out = {}
    for m in re.finditer(r"<img\b[^>]*>", html or "", re.I):
        tag = m.group(0)
        src = re.search(r"""src\s*=\s*["']?cid:([^"'\s>]+)""", tag, re.I)
        if not src:
            continue
        cid = src.group(1).strip().strip("<>").lower()
        alt = re.search(r"""alt\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I)
        alt = " ".join(((alt.group(1) or alt.group(2) or "") if alt else "").split())[:300]
        ctx = ""
        after = html[m.end(): m.end() + 1500]
        fc = re.search(r"<figcaption\b[^>]*>(.*?)</figcaption>", after, re.I | re.S)
        if fc and "<img" not in after[: fc.start()].lower():
            ctx = _plain(fc.group(1))
        if not ctx:
            before = html[max(0, m.start() - 4000): m.start()]
            blocks = list(re.finditer(r"<(h[1-6]|p|td|div)\b[^>]*>((?:(?!<(?:h[1-6]|p|td|div)\b).)*?)</\1>", before, re.I | re.S))
            for b in reversed(blocks):
                t = _plain(b.group(2))
                if len(t) >= 3:
                    ctx = t
                    break
        out.setdefault(cid, {"alt": alt, "context": ctx})
    return out


# ---------- text extraction ----------

def _join_one_word_lines(lines: list) -> list:
    """pypdf often gives one word per line on slides: runs of single-word lines become one line."""
    out, run = [], []
    for ln in lines + [""]:
        s = ln.strip()
        if s and " " not in s and len(s) <= 40:
            run.append(s)
            continue
        if run:
            out.append(" ".join(run) if len(run) > 1 else run[0])
            run = []
        if s:
            out.append(" ".join(s.split()))
    return out


def _norm_line(s: str) -> str:
    return re.sub(r"\d+", "#", " ".join(s.lower().split()))


def clean_pages(pages: list, label: str = "page") -> str:
    """Pages of extracted text -> one text with '--- page N ---' boundaries, single-word runs joined, and lines that
    repeat on most pages (disclaimers, footers, 'Page 3 of 48') removed."""
    split = [_join_one_word_lines((p or "").splitlines()) for p in pages]
    if len(split) >= 3:
        seen = {}
        for lines in split:
            for k in {_norm_line(x) for x in lines}:
                seen[k] = seen.get(k, 0) + 1
        common = {k for k, c in seen.items() if c >= max(3, int(0.6 * len(split)))}
        split = [[x for x in lines if _norm_line(x) not in common] for lines in split]
    parts = []
    for i, lines in enumerate(split, 1):
        if lines:
            parts.append(f"--- {label} {i} ---\n" + "\n".join(lines))
    return "\n".join(parts).strip()


def pdf_text(data: bytes, max_pages: int = 150, log=None) -> tuple:
    """(text, pages) of a PDF, or ("", 0) if it can't be read. pypdf is optional: without it the file is still kept."""
    sha = hashlib.sha256(data).hexdigest()
    if sha in _TEXT_CACHE:
        return _TEXT_CACHE[sha]
    try:
        from pypdf import PdfReader
    except ImportError:
        if log:
            log("  attachments: pypdf is not installed, PDF text not extracted (pip install pypdf)")
        return "", 0
    try:
        r = PdfReader(io.BytesIO(data), strict=False)
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:  # noqa: BLE001
                return "", 0
        n = len(r.pages)
        pages = []
        for p in list(r.pages)[:max_pages]:
            try:
                pages.append(p.extract_text() or "")
            except Exception:  # noqa: BLE001 - one bad page never loses the rest
                pages.append("")
        res = (clean_pages(pages), n)
    except Exception as e:  # noqa: BLE001 - untrusted input: any parse failure is just "no text"
        if log:
            log(f"  attachments: PDF text not readable ({type(e).__name__})")
        res = ("", 0)
    if len(_TEXT_CACHE) > 64:
        _TEXT_CACHE.clear()
    _TEXT_CACHE[sha] = res
    return res


def office_text(data: bytes, ext: str) -> tuple:
    """(text, slides/pages) of a pptx or docx (zip of XML; cheap). Zip bombs are refused by size."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
            return "", 0
        if ext == ".pptx":
            names = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
                           key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[-1]).group(1)))
            pages = []
            for n in names:
                x = z.read(n).decode("utf-8", "replace")
                paras = re.findall(r"<a:p\b.*?</a:p>", x, re.S)
                pages.append("\n".join(" ".join(re.findall(r"<a:t>([^<]*)</a:t>", p)) for p in paras))
            return clean_pages([_unescape(p) for p in pages], "slide"), len(names)
        if ext == ".docx" and "word/document.xml" in z.namelist():
            x = z.read("word/document.xml").decode("utf-8", "replace")
            paras = re.findall(r"<w:p\b.*?</w:p>", x, re.S)
            text = "\n".join(t for t in ("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", p)) for p in paras) if t.strip())
            return _unescape(text).strip(), 1
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, RuntimeError):
        pass
    return "", 0


def _unescape(s: str) -> str:
    import html
    return html.unescape(s)


# ---------- privacy ----------

def _private_names() -> list:
    try:
        from .stages import private_names
        return private_names()
    except Exception:  # noqa: BLE001
        return []


def scrub_text(text: str, cfg_m: dict) -> str:
    """The email body's ingest scrub (links.scrub_inbound: subscription lines, the owner's addresses), plus private
    network names (full names) replaced, as the output gates would."""
    from .links import scrub_inbound
    out = scrub_inbound(text, {"email_sources": cfg_m})
    for full in _private_names():
        out = re.sub(r"\b" + re.escape(full) + r"\b", "an industry expert", out)
    return out


def restricted(text: str) -> bool:
    """Marked not for redistribution / confidential: withheld, like a restricted forward."""
    from .mailsource import RESTRICTED_RE
    if RESTRICTED_RE.search(text or ""):
        return True
    return False


# ---------- collecting the parts of one message ----------

def collect(msg, html: str, cfg_m: dict, log=None) -> dict:
    """Attachments and inline images of a parsed email.Message -> {"parts": [...], "text": appended text,
    "skipped": {reason: count}}. Each part: filename, safe, mime, kind, inline, data, sha256, bytes, width, height,
    pages, text (full, scrubbed), alt, context. Never raises: a bad part is skipped."""
    a = acfg(cfg_m)
    res = {"parts": [], "text": "", "skipped": {}}
    if not a.get("enabled", True):
        return res
    max_file = float(a["max_mb_per_file"]) * 1024 * 1024
    max_msg = float(a["max_mb_per_message"]) * 1024 * 1024
    try:
        ctx = image_context(html)
    except Exception:  # noqa: BLE001 - untrusted HTML: no captions rather than no attachments
        ctx = {}
    total, n, seen = 0, 0, set()

    def skip(why):
        res["skipped"][why] = res["skipped"].get(why, 0) + 1

    for p in msg.walk():
        try:
            if p.is_multipart():
                continue
            mime = (p.get_content_type() or "").lower()
            disp = (p.get_content_disposition() or "").lower()
            fname = p.get_filename() or ""
            if mime in ("text/html", "text/plain") and disp != "attachment":
                continue                                  # the body (mailsource._body)
            if mime == "application/octet-stream" and fname:
                mime = _BY_EXT.get("." + fname.rsplit(".", 1)[-1].lower(), mime) if "." in fname else mime
            kind = kind_of(mime)
            if not kind:
                if disp == "attachment" or fname:
                    skip("type")
                continue
            if kind == "image" and not a.get("keep_images", True):
                skip("images off")
                continue
            data = p.get_payload(decode=True) or b""
            if not data:
                continue
            if len(data) > max_file:
                skip("too large")
                continue
            if total + len(data) > max_msg:
                skip("message cap")
                continue
            sha = hashlib.sha256(data).hexdigest()
            if sha in seen:
                continue
            w = h = 0
            cid = (p.get("Content-ID") or "").strip().strip("<>").lower()
            inline = disp == "inline" or (disp != "attachment" and bool(cid))
            if kind == "image":
                w, h = image_size(data)
                if len(data) < int(a["min_image_bytes"]) or (w and h and min(w, h) < int(a["min_image_px"])):
                    skip("tiny image")
                    continue
            n += 1
            safe = safe_name(fname or (f"image-{n}" if kind == "image" else f"attachment-{n}"), mime, n)
            text, pages = "", 0
            if kind == "pdf":
                text, pages = pdf_text(data, int(a["max_pdf_pages"]), log)
            elif kind == "office" and safe.endswith((".pptx", ".docx")):
                text, pages = office_text(data, safe[-5:])
            if text and restricted(text):
                skip("restricted")
                n -= 1
                continue
            text = scrub_text(text, cfg_m).strip() if text else ""
            info = ctx.get(cid, {}) if cid else {}
            seen.add(sha)
            total += len(data)
            res["parts"].append({"n": n, "filename": " ".join(str(fname).split())[:200] or safe, "safe": safe,
                                 "mime": mime, "kind": kind, "inline": inline, "data": data, "sha256": sha,
                                 "bytes": len(data), "width": w, "height": h, "pages": pages, "text": text,
                                 "alt": scrub_text(info.get("alt", ""), cfg_m)[:300],
                                 "context": scrub_text(info.get("context", ""), cfg_m)[:300]})
        except Exception:  # noqa: BLE001 - untrusted MIME: one bad part never loses the message
            skip("unreadable")
    budget = int(a["max_attach_chars"])
    chunks = []
    for part in res["parts"]:
        if not part["text"] or budget <= 0:
            continue
        unit = "slides" if part["safe"].endswith(".pptx") else "pages"
        head = f"Attached: {part['safe']}" + (f" ({part['pages']} {unit})" if part["pages"] else "")
        body = part["text"][:budget]
        if len(part["text"]) > budget:
            body = body.rsplit("\n", 1)[0] + "\n[... attachment text cut here; the full text is in the asset store]"
        budget -= len(body)
        chunks.append(head + "\n" + body)
    res["text"] = "\n\n".join(chunks)
    return res


def meta(parts: list) -> list:
    """What the archived item says about its attachments (no bytes, no text)."""
    return [{"filename": p["safe"], "kind": p["kind"], "mime": p["mime"], "sha256": p["sha256"], "bytes": p["bytes"],
             "inline": p["inline"], **({"pages": p["pages"]} if p["pages"] else {}),
             **({"width": p["width"], "height": p["height"]} if p["width"] else {})} for p in parts]


# ---------- the store ----------

def read_index(root: Path) -> list:
    rows = []
    p = root / INDEX
    if p.exists():
        for ln in p.read_text("utf-8").splitlines():
            try:
                rows.append(json.loads(ln))
            except json.JSONDecodeError:
                pass
    return rows


def private_hashes(root: Path) -> set:
    """sha256 of every stored asset: the site scan refuses a published file with one of these."""
    return {r.get("sha256") for r in read_index(root) if r.get("sha256")}


def private_urls(root: Path) -> set:
    """Original URLs of linked images that came from a forward or shared material: never shown on the site, even
    hotlinked (the chart of the day only shows public newsletter images; this is the site scan's backstop)."""
    out = set()
    for r in read_index(root):
        src, u = str(r.get("source") or ""), r.get("src_url")
        if u and (src in ("Forwarded by Steven", "Shared by the editor") or src.endswith(("(forwarded)", "(shared)"))):
            out.add(u)
    return out


class Store:
    """Saves the parts of kept emails under data/assets, deduped by content hash, within the run's size cap."""

    def __init__(self, root: Path, cfg_m: dict, run_id: str = "", log=None, dry_run: bool = False):
        self.root, self.cfg_m, self.run_id, self.dry = Path(root), cfg_m, run_id, dry_run
        self.a = acfg(cfg_m)
        self.log = log or (lambda *_: None)
        self.max_run = float(self.a["max_mb_per_run"]) * 1024 * 1024
        rows = read_index(self.root)
        self.paths = {}
        for r in rows:
            self.paths.setdefault(r.get("sha256"), r.get("path"))
        self.pairs = {(r.get("sha256"), r.get("item_id")) for r in rows}
        self.stats = {"messages": 0, "saved": 0, "linked": 0, "known": 0, "bytes": 0, "skipped": {}}

    def _skip(self, why: str, k: int = 1) -> None:
        self.stats["skipped"][why] = self.stats["skipped"].get(why, 0) + k

    def add(self, item: dict, raw: bytes, msg=None) -> dict:
        """Collect and save the parts of one kept email (raw RFC822). Never raises."""
        try:
            if msg is None:
                import email
                msg = email.message_from_bytes(raw)
            from .mailsource import _body
            html, _ = _body(msg)
            got = collect(msg, html, self.cfg_m)
        except Exception as e:  # noqa: BLE001
            self.log(f"  attachments: message not readable ({type(e).__name__})")
            self._skip("unreadable")
            return self.stats
        for why, k in got["skipped"].items():
            self._skip(why, k)
        if got["parts"]:
            self.stats["messages"] += 1
        return self.save_parts(item, got["parts"])

    def save_parts(self, item: dict, parts: list) -> dict:
        """Save collected parts of one kept item (attachments, inline images, or linked images fetched by
        pipeline/linkedimages.py with origin "linked" and src_url) and index them. Never raises on a part."""
        day = (item.get("published") or dt.date.today().isoformat())[:10]
        iid = re.sub(r"[^A-Za-z0-9_-]", "", str(item.get("id") or ""))[:40] or "item"
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            day = dt.date.today().isoformat()
        base = (self.root / STORE).resolve()
        for p in parts:
            if (p["sha256"], iid) in self.pairs:
                self.stats["known"] += 1
                continue
            path = self.paths.get(p["sha256"])
            new_file = not path
            if new_file:
                if self.stats["bytes"] + p["bytes"] > self.max_run:
                    self._skip("run cap")
                    continue
                dest = (base / day / iid / f"{p['n']}-{p['safe']}").resolve()
                if base not in dest.parents:               # belt and braces: safe_name already prevents this
                    self._skip("bad path")
                    continue
                path = str(dest.relative_to(self.root.resolve()))
                if not self.dry:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dest.with_name(dest.name + ".part")
                    tmp.write_bytes(p["data"])
                    tmp.replace(dest)
                    if p["text"]:
                        dest.with_name(dest.name + ".txt").write_text(p["text"] + "\n", "utf-8")
                self.stats["bytes"] += p["bytes"]
                self.stats["saved"] += 1
            else:
                self.stats["linked"] += 1
            row = {"asset_id": p["sha256"][:16], "item_id": iid, "day": day, "source": item.get("person", ""),
                   "subject": (item.get("title") or "")[:200], "filename": p["filename"], "path": path,
                   "mime": p["mime"], "bytes": p["bytes"], "sha256": p["sha256"], "kind": p["kind"],
                   "inline": p["inline"], "text_chars": len(p["text"]),
                   "text_path": (path + ".txt") if p["text"] else "",
                   **({"pages": p["pages"]} if p["pages"] else {}),
                   **({"width": p["width"], "height": p["height"]} if p["kind"] == "image" else {}),
                   **({"alt": p["alt"], "context": p["context"], "caption": "", "described": False}
                      if p["kind"] == "image" else {}),
                   **({"origin": p["origin"]} if p.get("origin") else {}),
                   **({"src_url": p["src_url"]} if p.get("src_url") else {}),
                   "saved_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "run_id": self.run_id}
            self.paths[p["sha256"]] = path
            self.pairs.add((p["sha256"], iid))
            if not self.dry:
                ip = self.root / INDEX
                ip.parent.mkdir(parents=True, exist_ok=True)
                with ip.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return self.stats

    def summary(self) -> str:
        s = self.stats
        sk = ", ".join(f"{k} {v}" for k, v in sorted(s["skipped"].items()))
        return (f"{s['saved']} new file(s) ({s['bytes'] / 1048576:.1f} MB) from {s['messages']} email(s), "
                f"{s['linked']} linked to an existing copy, {s['known']} already stored"
                + (f"; skipped: {sk}" if sk else ""))
