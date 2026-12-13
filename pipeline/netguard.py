"""Requests to URLs that came from content (links in posts, newsletters, model output) may only reach the
public internet: never localhost, the LAN, link-local or cloud-metadata addresses (server-side request
forgery from the Mac). Applied to every request, including each redirect hop, via an httpx event hook."""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse


class BlockedURL(RuntimeError):
    pass


class DNSError(ConnectionError):
    """The host name did not resolve at all (12-01 → 12-08: the Mac had no DNS). A network failure, not a blocked
    address: the request is refused all the same, but it is reported as what it is, so an outage morning is not
    read as 80 sources pointing at private addresses (pipeline/netcheck.py)."""


_BAD_SUFFIX = (".local", ".lan", ".internal", ".home", ".localhost", ".arpa")


_CACHE: dict = {}


def _host_ok(host: str) -> bool:
    """Checked again after 60 s at most (a long cache would widen a DNS-rebinding window)."""
    import time
    hit = _CACHE.get(host)
    if hit and time.monotonic() - hit[1] < 60:
        return hit[0]
    ok = _host_ok_now(host)
    if ok is None:                         # no answer from DNS: refused, but not cached (the network comes back)
        return False
    _CACHE[host] = (ok, time.monotonic())
    return ok


def _host_ok_now(host: str):
    """True: public. False: private, loopback, link-local or a local name. None: the name did not resolve."""
    host = (host or "").strip("[]").lower()
    if not host or host == "localhost" or host.endswith(_BAD_SUFFIX):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return None
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


def is_public_url(url: str) -> bool:
    u = urlparse(url or "")
    return u.scheme in ("http", "https") and _host_ok(u.hostname or "")


def _unresolvable(host: str) -> bool:
    """A name (not an address literal, not a local name) that DNS gives no answer for right now."""
    host = (host or "").strip("[]").lower()
    if not host or host == "localhost" or host.endswith(_BAD_SUFFIX):
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    try:
        socket.getaddrinfo(host, None)
        return False
    except OSError:
        return True


def check(url: str) -> None:
    """Raise BlockedURL for a non-public target; DNSError when the name does not resolve (still refused)."""
    if not is_public_url(url):
        u = urlparse(url or "")
        if u.scheme in ("http", "https") and _unresolvable(u.hostname or ""):
            raise DNSError(f"DNS lookup failed for {u.hostname!r} (network down?)")
        raise BlockedURL(f"blocked non-public URL: {u.hostname or url!r}")


def hook(request) -> None:
    """httpx event hook: refuse any request (including redirects) to a non-public address."""
    check(str(request.url))


def client(**kw):
    import httpx
    hooks = kw.pop("event_hooks", {}) or {}
    hooks.setdefault("request", []).append(hook)
    return httpx.Client(event_hooks=hooks, **kw)
