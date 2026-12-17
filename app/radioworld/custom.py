"""Stations the user adds: from a link (a stream, a playlist or the station's web page) or a playlist file."""
import html
import http.client
import re
import time
import urllib.parse
import urllib.request
import uuid

from . import USER_AGENT, catalog

AUDIO_TYPES = ("audio/", "application/ogg", "video/mp2t", "application/octet-stream")
PLAYLIST_TYPES = ("mpegurl", "scpls", "pls+xml", "xspf")
NETWORK_ERRORS = (OSError, ValueError, http.client.HTTPException)


def station(name, url, logo=""):
    return {"kind": "station", "uuid": f"my-{uuid.uuid4()}", "name": name, "url": url, "logo": logo,
            "tags": [], "cc": "", "state": ""}


def parse_playlist(text):
    """[(name, address)] from the text of an .m3u, .pls or .xspf file."""
    text = text.lstrip("\ufeff \r\n")
    if text[:10].lower() == "[playlist]":
        fields = {}
        for line in text.splitlines():
            k, _, v = line.partition("=")
            fields[k.strip().lower()] = v.strip()
        found = [(fields.get(f"title{k[4:]}", ""), v) for k, v in fields.items() if re.fullmatch(r"file\d+", k)]
    elif "<track" in text:
        tag = lambda name, body: html.unescape((re.search(rf"<{name}>(.*?)</{name}>", body, re.S) or ["", ""])[1]).strip()
        found = [(tag("title", x), tag("location", x)) for x in re.findall(r"<track.*?</track>", text, re.S)]
    else:
        found, name = [], ""
        for line in map(str.strip, text.splitlines()):
            if line.upper().startswith("#EXTINF"):
                name = line.partition(",")[2].strip()
            elif line and not line.startswith("#"):
                found.append((name, line))
                name = ""
    return [(n, u) for n, u in found if re.match(r"https?://", u, re.I)]


def name_from(url):
    return (urllib.parse.urlsplit(url).hostname or url).removeprefix("www.")


def _look(url, timeout=8, live_only=False):
    """(kind, final address, name, text) where kind is "audio", "hls", "playlist" or "page"."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Icy-MetaData": "1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        ctype = (r.headers.get("Content-Type") or "").lower()
        name = (r.headers.get("icy-name") or "").strip()
        start = r.read(512)
        if any(p in ctype for p in PLAYLIST_TYPES) or start.lstrip(b"\xef\xbb\xbf \r\n")[:9].lower().startswith((b"#extm3u", b"[playlist")):
            text = (start + r.read(200_000)).decode("utf-8", "replace")
            return ("hls" if "#EXT-X-" in text else "playlist"), r.url, name, text
        if "html" in ctype or start.lstrip()[:1] == b"<":
            return "page", r.url, name, (start + r.read(3_000_000)).decode("utf-8", "replace")
        if ctype.startswith(AUDIO_TYPES) or r.headers.get("icy-br") or start[:4] in (b"OggS", b"fLaC") or start[:3] == b"ID3":
            if live_only and int(r.headers.get("Content-Length") or 0) in range(1, 1_000_000_000):
                raise ValueError("a recording, not a live stream")
            return "audio", url, name, ""
    raise ValueError("not a stream")


def probe(link):
    """Finds the playable stream behind [link]. Returns (address, suggested name, logo); raises if there's none."""
    link = link.strip()
    if "://" not in link:
        link = "http://" + link
    if urllib.parse.urlsplit(link).scheme.lower() not in ("http", "https"):
        raise ValueError("only http and https links")
    try:
        kind, final, name, text = _look(link)
    except http.client.BadStatusLine as e:
        if "ICY" in str(e):  # an old Shoutcast server; plays fine
            return link, name_from(link), ""
        raise
    if kind in ("audio", "hls"):
        return link, name or name_from(link), ""
    if kind == "playlist":
        for title, url in parse_playlist(text)[:5]:
            try:
                kind, _, icy, _ = _look(url)
            except NETWORK_ERRORS:
                continue
            if kind in ("audio", "hls"):
                return url, title or icy or name_from(url), ""
        raise ValueError("nothing playable in the playlist")
    return _search_page(final, text)


_meta = lambda text, prop: html.unescape(
    (re.search(rf"<meta[^>]+{prop}[\"'][^>]+content=[\"']([^\"']+)", text) or ["", ""])[1]).strip()


def _search_page(page, text):
    """A station's web page: looks the site up in the station list, then for streams on the page and its "listen" pages."""
    title = html.unescape((re.search(r"<title[^>]*>(.*?)</title>", text, re.S) or ["", ""])[1]).strip()
    host = name_from(page)
    parts = [x.strip() for x in re.split(r"\s[-–—|:•]\s|\|", title)]
    words = dict.fromkeys(w for w in [host.split(".")[-2] if "." in host else host, _meta(text, "og:site_name"), *parts] if 2 < len(w) < 50)
    if known := catalog.by_homepage(host, list(words)[:4]):
        return known["url"], known["name"], known["logo"]

    logo = _meta(text, "og:image")
    logo = urllib.parse.urljoin(page, logo) if logo else ""
    name = _meta(text, "og:site_name") or title[:80]
    deadline = time.monotonic() + 30
    found = _stream_on(page, text, deadline)
    if not found:
        links = [urllib.parse.urljoin(page, html.unescape(u)) for u in re.findall(r"<(?:a|iframe)[^>]+(?:href|src)=[\"']([^\"'#]+)", text)]
        links = [u for u in dict.fromkeys(links) if re.search(r"listen|player|live|direct|stream|escuch|ouvir|ecout|ascolt|radio", u.lower())
                 and u.startswith("http") and u != page]
        for link in sorted(links, key=lambda u: not re.search(r"listen|player|live", u.lower()))[:4]:
            if time.monotonic() > deadline:
                break
            try:
                kind, final, icy, body = _look(link, 6, live_only=True)
            except NETWORK_ERRORS:
                continue
            found = (link, icy) if kind in ("audio", "hls") else _stream_on(final, body, deadline) if kind == "page" else None
            if found:
                break
    if not found:
        raise ValueError("no stream found on the page")
    return found[0], name or found[1] or host, logo


def _stream_on(page, text, deadline):
    """(address, the stream's own name) of the first address on a page that turns out to be a live stream."""
    plain = html.unescape(text).replace("\\/", "/").replace("\\u002F", "/")
    urls = re.findall(r"https?://[^\s\"'<>\\)]+", plain)
    urls += [urllib.parse.urljoin(page, u) for u in re.findall(r"<(?:audio|source)[^>]+src=[\"']([^\"']+)", plain)]

    def score(u):
        u = u.lower()
        path = urllib.parse.urlsplit(u).path
        if re.search(r"\.(js|css|png|jpe?g|svg|webp|gif|ico|woff2?|html?|xml|json)$", path):
            return 0
        return (4 * bool(re.search(r"\.(m3u8?|pls|aac)$|;", path)) + 3 * bool(re.search(r"stream|icecast|shoutcast|listen|/live", u))
                + 2 * bool(re.search(r":\d{4,5}/", u)) + bool(path.endswith(".mp3")))
    ranked = sorted((u for u in dict.fromkeys(urls) if score(u)), key=score, reverse=True)
    for url in ranked[:8]:
        if time.monotonic() > deadline:
            break
        try:
            kind, _, name, body = _look(url, 5, live_only=True)
        except NETWORK_ERRORS:
            continue
        if kind == "playlist" and parse_playlist(body):
            return parse_playlist(body)[0][1], name
        if kind in ("audio", "hls"):
            return url, name
    return None
