"""Small HTTP requests, and following playlist addresses to the real stream."""
import re
import urllib.parse
import urllib.request

from . import USER_AGENT

quote = lambda s: urllib.parse.quote(s, safe="")


def get(url, timeout=15, limit=20_000_000):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)


def resolve(url):
    """.pls and .m3u addresses are little text files that hold the stream's address; other ones are returned as is."""
    for _ in range(3):
        if not urllib.parse.urlsplit(url).path.lower().endswith((".pls", ".m3u")):
            break
        text = get(url, 10, 100_000).decode("utf-8", "replace")
        found = re.search(r"https?://[^\s<>\"]+", text)
        if "#EXT-X-" in text or not found:
            break
        url = found[0]
    return url
