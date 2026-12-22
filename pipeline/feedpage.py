"""A readable page for the podcast feeds (12-21).

Opening podcast.xml or deepdive.xml in a browser showed raw XML. Both feeds now carry an xml-stylesheet processing
instruction pointing at feed.xsl, which browsers apply to render a plain page: the show, the feed address with a copy
button, one-click links for Apple Podcasts, Overcast and Pocket Casts, and the latest episodes with a player.
Podcast apps ignore the instruction and read the same RSS as before, at the same URLs.

Chrome dropped XSLT (12-21: the live deepdive.xml showed "This document cannot be formatted as intended. It uses
XSLT, which the browser does not support"), so the site's buttons and links now go to subscribe.html, a plain HTML
page built here with both shows; feed.xsl stays for Safari and Firefox users who open a feed directly."""
from __future__ import annotations

from pathlib import Path

from . import brand

XSL_NAME = "feed.xsl"
STYLESHEET_PI = f'<?xml-stylesheet type="text/xsl" href="{XSL_NAME}"?>'
EPISODES_SHOWN = 15

_PAGE_CSS = '''
*{box-sizing:border-box}html{color-scheme:light dark}
body{margin:0;color:var(--ink);background:var(--pale);font:17px/1.6 var(--font)}
a{color:var(--teal)}
@media (prefers-color-scheme:dark){a{color:var(--on-deep)}}
.mast{background:var(--teal);color:#fff}.mast .in{max-width:780px;margin:0 auto;padding:18px 20px;display:flex;gap:14px;align-items:center}
.mast img{width:64px;height:64px;border-radius:12px;flex:none}.mast h1{font-size:24px;line-height:1.15;margin:0}
.mast a{color:var(--on-teal);font-size:13px}
.shell{max-width:780px;margin:0 auto;padding:22px 20px 60px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px 20px;margin:0 0 18px}
.panel h2{margin:0 0 8px;font-size:20px}.muted{color:var(--muted)}.small{font-size:14px}
.feedrow{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:10px 0}
code{background:var(--pale);border:1px solid var(--line);border-radius:8px;padding:6px 10px;font-size:14px;word-break:break-all}
.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:10px}
.button,button{display:inline-flex;padding:9px 16px;border-radius:999px;background:var(--panel);border:1px solid var(--line);
color:var(--ink);text-decoration:none;font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.button:hover,button:hover{border-color:var(--teal)}
.button.primary{background:var(--teal);border-color:var(--teal);color:#fff}
.ep{border-top:1px solid var(--line);padding:14px 0}.ep:first-of-type{border-top:0}
.ep h3{margin:0 0 2px;font-size:17px}.ep audio{width:100%;margin-top:8px}
'''

_SCRIPT = '''
var u = location.href.split('#')[0];
var bare = u.replace(/^https?:\\/\\//, '');
function setHref(id, v) { var el = document.getElementById(id); if (el) { el.href = v; } }
document.addEventListener('DOMContentLoaded', function () {
  document.getElementById('feedurl').textContent = u;
  setHref('lk-apple', 'podcast://' + bare);
  setHref('lk-overcast', 'overcast://x-callback-url/add?url=' + encodeURIComponent(u));
  setHref('lk-pocket', 'pktc://subscribe/' + bare);
  document.getElementById('copy').addEventListener('click', function () {
    var b = this;
    if (navigator.clipboard) { navigator.clipboard.writeText(u).then(function () { b.textContent = 'Copied'; }); }
  });
});
'''


def build_xsl(root: Path | None = None) -> str:
    """feed.xsl: XSLT 1.0 (what browsers run), styled with the site's brand tokens."""
    tokens = brand.css_tokens(root)
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform"
  xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<xsl:output method="html" encoding="UTF-8" indent="yes" doctype-system="about:legacy-compat"/>
<xsl:template match="/rss/channel">
<html lang="en"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title><xsl:value-of select="title"/> (podcast feed)</title>
<style>{tokens}{_PAGE_CSS}</style>
<script>{_SCRIPT}</script></head>
<body>
<div class="mast"><div class="in">
<xsl:if test="itunes:image/@href"><img alt=""><xsl:attribute name="src"><xsl:value-of select="itunes:image/@href"/></xsl:attribute></img></xsl:if>
<div><h1><xsl:value-of select="title"/></h1><a><xsl:attribute name="href"><xsl:value-of select="link"/></xsl:attribute>Back to the site</a></div>
</div></div>
<div class="shell">
<div class="panel"><p style="margin-top:0"><xsl:value-of select="description"/></p></div>
<div class="panel"><h2>This is a podcast feed</h2>
<p>Copy this address into your podcast app to subscribe.</p>
<div class="feedrow"><code id="feedurl"></code><button type="button" id="copy">Copy feed URL</button></div>
<div class="actions">
<a class="button primary" id="lk-apple" href="#">Apple Podcasts</a>
<a class="button" id="lk-overcast" href="#">Overcast</a>
<a class="button" id="lk-pocket" href="#">Pocket Casts</a></div>
<p class="small muted">Other apps: look for "Add by URL" or "Add RSS feed" and paste the address.</p></div>
<div class="panel"><h2>Latest episodes</h2>
<xsl:for-each select="item[position() &lt;= {EPISODES_SHOWN}]">
<div class="ep"><h3><a><xsl:attribute name="href"><xsl:value-of select="link"/></xsl:attribute><xsl:value-of select="title"/></a></h3>
<div class="small muted"><xsl:value-of select="substring(pubDate, 1, 16)"/></div>
<p class="small"><xsl:value-of select="description"/></p>
<xsl:if test="enclosure/@url"><audio controls="controls" preload="none"><xsl:attribute name="src"><xsl:value-of select="enclosure/@url"/></xsl:attribute></audio></xsl:if>
</div></xsl:for-each></div>
</div></body></html>
</xsl:template>
</xsl:stylesheet>
'''


SUBSCRIBE = "subscribe.html"
# How to add a feed by its address, per app (one wording for subscribe.html and the home page's Listen panel)
APP_STEPS = [("Apple Podcasts", "Library → ··· (top right) → Follow a Show by URL → paste"),
             ("Overcast", "+ (top right) → Add URL → paste"),
             ("Pocket Casts", "Search → paste the feed address"),
             ("Other apps", "look for “Add by URL” or “Add RSS feed”, then paste")]


def how_to_html() -> str:
    """The simple how-to (Steven, 12-22: "make sure there is a how-to aspect that is simple on the website")."""
    import html
    apps = "".join(f"<li><b>{html.escape(a)}:</b> {html.escape(t)}</li>" for a, t in APP_STEPS)
    return ('<div class="panel" id="how"><h2>How to listen, in three steps</h2><ol>'
            '<li><b>On your phone, tap your app\'s button below</b> (Apple Podcasts, Overcast or Pocket Casts). Done.</li>'
            '<li><b>Or copy the feed address</b> with the "Copy feed URL" button: the daily show, or the deep dives on '
            'their own.</li><li><b>Paste it into your podcast app:</b><ul>' + apps + '</ul></li></ol>'
            '<p class="small muted">New episodes then arrive on their own every morning. The feed address is meant for '
            'apps; opened in a browser it shows code.</p></div>')


def subscribe_html(root: Path | None, base_url: str, shows: list) -> str:
    """subscribe.html: one panel per show (id, title, description, feed file, cover file), each with the feed address,
    a copy button and one-click links for Apple Podcasts, Overcast and Pocket Casts. Static HTML, any browser."""
    import html
    from urllib.parse import quote
    e = html.escape
    base = (base_url or "").rstrip("/")
    panels = []
    for sid, title, desc, feed, cover in shows:
        url = f"{base}/{feed}" if base else feed
        bare = url.split("://", 1)[-1]
        panels.append(
            f'<div class="panel" id="{e(sid)}"><div style="display:flex;gap:14px;align-items:center">'
            + (f'<img src="{e(cover)}" alt="" width="72" height="72" style="border-radius:12px;flex:none">' if cover else "")
            + f'<h2 style="margin:0">{e(title)}</h2></div><p>{e(desc)}</p>'
            f'<div class="actions"><a class="button primary" href="podcast://{e(bare)}">Apple Podcasts</a>'
            f'<a class="button" href="overcast://x-callback-url/add?url={e(quote(url, safe=""))}">Overcast</a>'
            f'<a class="button" href="pktc://subscribe/{e(bare)}">Pocket Casts</a></div>'
            f'<p class="small muted" style="margin-bottom:4px">Any other app: "Add by URL" or "Add RSS feed", then paste:</p>'
            f'<div class="feedrow"><code>{e(url)}</code><button type="button" data-copy="{e(url)}">Copy feed URL</button></div></div>')
    script = ("document.querySelectorAll('[data-copy]').forEach(function(b){b.addEventListener('click',function(){"
              "if(navigator.clipboard){navigator.clipboard.writeText(b.dataset.copy).then(function(){b.textContent='Copied';});}"
              "});});")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Subscribe to the podcast · AI Briefing</title>'
            f'<style>{brand.css_tokens(root)}{_PAGE_CSS}</style></head><body>'
            '<div class="mast"><div class="in"><div><h1>Subscribe to the podcast</h1>'
            '<a href="index.html">Back to the site</a></div></div></div><div class="shell">'
            + how_to_html() + "".join(panels)
            + '<p class="small muted">Prefer email? <a href="index.html#email">Get the briefing by email</a>.</p>'
            f'</div><script>{script}</script></body></html>\n')
