"""Stations (built in: stations.db, made by tools/gen_data.py), podcasts (Apple's directory) and countries."""
import html
import json
import re
import sqlite3
import time
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import net
from .i18n import HEBREW, t

HERE = Path(__file__).parent
COUNTRIES = json.loads((HERE / "countries.json").read_text(encoding="utf-8"))
REGION_THRESHOLD = 200
PODCAST_GENRES = [(1311, "news"), (1303, "comedy"), (1324, "society"), (1488, "true_crime"), (1316, "sports"),
                  (1321, "business"), (1487, "history"), (1304, "education"), (1310, "music"), (1307, "health"),
                  (1315, "science"), (1318, "technology"), (1309, "tv_film"), (1305, "kids"), (1314, "religion"),
                  (1301, "arts"), (1483, "fiction"), (1502, "leisure")]
SERVERS = ["de1.api.radio-browser.info", "de2.api.radio-browser.info", "fi1.api.radio-browser.info"]


def fresh_address(uuid):
    """The address the radio-browser.info website has today for a station that doesn't answer, or None. It's the only thing
    the station list ever asks of the internet."""
    if re.fullmatch(r"[0-9a-f-]{36}", uuid):  # not ours or the user's own
        for host in SERVERS:
            try:
                found = json.loads(net.get(f"https://{host}/json/stations/byuuid/{uuid}", 10))
                return (found[0].get("url_resolved") or found[0].get("url")) if found else None
            except (OSError, ValueError):
                pass
    return None


_COLUMNS = "uuid, name, url, logo, tags, cc, state"


def _ask(query, values=()):
    db = sqlite3.connect((HERE / "stations.db").as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        return db.execute(query, values).fetchall()
    finally:
        db.close()


def _stations(where, values, limit, offset=0):
    rows = _ask(f"SELECT {_COLUMNS} FROM stations WHERE {where or 'TRUE'} ORDER BY place LIMIT ? OFFSET ?", (*values, limit, offset))
    return [{"kind": "station", "uuid": uuid, "name": name, "url": url, "logo": logo, "tags": [x for x in tags.split(",") if x],
             "cc": cc, "state": state} for uuid, name, url, logo, tags, cc, state in rows]


def _fold(text):
    """Without capitals and accents."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))


# ---- Israel: the stations and podcasts of its own app, Sabres

_il = json.loads((HERE / "israel.json").read_text(encoding="utf-8"))
_labels = _il["labels"]["he" if HEBREW else "en"]
ISRAEL = [{"kind": "station", "uuid": "il-" + s["id"], "name": s["name"] if HEBREW else s["nameEn"] or s["name"],
           "other": s["nameEn"] if HEBREW else s["name"], "desc": s["desc"] if HEBREW else s["descEn"] or s["desc"],
           "url": s["urls"][0], "backups": s["urls"][1:], "logo": s["logo"], "tags": [s["category"]], "cc": "IL", "state": ""}
          for s in _il["stations"]]
ISRAEL_PODCASTS = [{"kind": "podcast", **p} for p in _il["podcasts"]]
_by_id = {s["uuid"]: s for s in ISRAEL}


def current(item):
    """A saved Israeli station as it is in the list now, in case its address changed since."""
    return _by_id.get(item.get("uuid"), item)


def picture_path(logo):
    """The file behind a picture that comes with the app ("app:name.png"); None for other ones."""
    return HERE / "pictures" / logo[4:] if logo.startswith("app:") else None


def genres(cc, items):
    """[(value, label)] for the station list."""
    if cc == "IL":
        return [(c, _labels["cat_" + c]) for c in _il["categories"]]
    return [(tag, tag) for tag in top_tags(items)]


def podcast_genres(cc):
    if cc == "IL":
        return [(c, _labels["pcat_" + c]) for c in _il["podcastCategories"]]
    return [(i, t("genre_" + g)) for i, g in PODCAST_GENRES]


def _find(items, text):
    text = text.lower()
    return [i for i in items if text in f"{i['name']} {i.get('other', '')} {i.get('author', '')}".lower()]


def subtitle(s):
    return s.get("desc") or " · ".join(s.get("tags", [])[:3]) or s.get("state", "")


def _norm(s):
    s = unicodedata.normalize("NFD", s.lower())
    return "".join(c for c in s if c.isalnum())


PART = 300  # stations given at a time


def stations(cc=None, states=None, tag=None, name=None, limit=PART, offset=0):
    """Most listened first; every filter is optional. [offset] is for the next part of a long list."""
    if cc == "IL" and offset:
        return []
    if cc == "IL":
        return [s for s in (_find(ISRAEL, name) if name else ISRAEL) if not tag or tag in s["tags"]]
    where, values = [], []
    if cc:
        where.append("cc = ?")
        values.append(cc)
    if tag:
        where.append("instr(tags, ?)")
        values.append(f",{tag},")
    if states:
        where.append(f"state IN ({','.join('?' * len(states))})")
        values += states
    if name:
        where.append("instr(words, ?)")
        values.append(_fold(name))
    out = _stations(" AND ".join(where), values, limit, offset)
    return _find(ISRAEL, name) + out if name and not cc and not tag and not offset else out


def by_homepage(host, words):
    """The most listened station whose web site is [host], among those with one of [words] in their name."""
    for word in words:
        if found := _stations("site = ? AND instr(words, ?)", (host, _fold(word)), 1):
            return found[0]
    return None


def regions(cc):
    """[{label, names, count}], biggest first; empty for countries with few stations."""
    rows = _ask("SELECT state, count(*) FROM stations WHERE cc = ? GROUP BY state", (cc,))
    if sum(count for _, count in rows) <= REGION_THRESHOLD:
        return []
    groups = {}
    for name, count in rows:
        if len(name) > 2:
            words = re.sub(r"\b(state|province|region|oblast|county|of|the)\b", "", name.lower())
            groups.setdefault(_norm(words) or _norm(name), []).append((count, name))
    out = [{"label": max(g)[1], "names": [n for _, n in g], "count": sum(c for c, _ in g)} for g in groups.values()]
    return sorted((r for r in out if r["count"] >= 2), key=lambda r: -r["count"])


def top_tags(items, n=24):
    counts = Counter(tag for s in items for tag in s["tags"])
    return [tag for tag, c in counts.most_common(n) if c >= 2]


def _big(url):
    return re.sub(r"/\d+x\d+(bb)?\.(png|jpg)$", "/300x300bb.jpg", url or "")


def podcasts(cc, genre=None):
    if cc == "IL":
        return [p for p in ISRAEL_PODCASTS if not genre or p["category"] == genre]

    def chart(c):
        g = f"/genre={genre}" if genre else ""
        feed = json.loads(net.get(f"https://itunes.apple.com/{c.lower()}/rss/toppodcasts/limit=100{g}/json")).get("feed", {})
        entries = feed.get("entry", [])
        out = []
        for e in entries if isinstance(entries, list) else [entries]:
            out.append({"kind": "podcast", "id": int(e["id"]["attributes"]["im:id"]), "name": e["im:name"]["label"],
                        "author": e.get("im:artist", {}).get("label", ""),
                        "logo": _big((e.get("im:image") or [{}])[-1].get("label", ""))})
        return out
    try:
        found = chart(cc)
    except (OSError, ValueError, KeyError):
        found = []
    return found or chart("US")


def search_podcasts(term, cc=None):
    q = f"&country={cc.lower()}" if cc else ""
    r = json.loads(net.get(f"https://itunes.apple.com/search?media=podcast&entity=podcast&limit=60{q}&term={net.quote(term)}"))
    ours = _find(ISRAEL_PODCASTS, term) if cc == "IL" else []
    have = {p["id"] for p in ours}
    return ours + [{"kind": "podcast", "id": p["collectionId"], "name": p.get("collectionName", ""),
             "author": p.get("artistName", ""), "logo": p.get("artworkUrl600") or p.get("artworkUrl100") or "",
             "feed": p.get("feedUrl") or ""}
            for p in r.get("results", []) if "collectionId" in p and p["collectionId"] not in have]


def _seconds(text):
    """ "1:02:03", "62:03" or "3723"."""
    total = 0
    for part in (text or "").split(".")[0].split(":"):
        if not part.strip().isdigit():
            return 0
        total = total * 60 + int(part)
    return total


def _feed_episodes(podcast):
    """From the show's own feed. Some are huge or a little broken, so it reads only as far as it needs."""
    reader = ET.XMLPullParser(("end",))
    out = {}
    try:
        data = net.get(podcast["feed"], 30, 12_000_000)
        for i in range(0, len(data), 65536):
            reader.feed(data[i:i + 65536])
            for _, node in reader.read_events():
                if node.tag != "item":
                    continue
                text = lambda tag: (node.findtext(tag) or "").strip()
                sound = node.find("enclosure")
                url = sound.get("url", "").strip() if sound is not None else ""
                if url:
                    try:
                        when = parsedate_to_datetime(text("pubDate")).timestamp()
                    except (ValueError, TypeError):
                        when = 0
                    out.setdefault(text("guid") or url, {
                        "kind": "episode", "id": text("guid") or url, "name": text("title") or "—", "url": url,
                        "podcast": podcast["name"], "logo": podcast["logo"], "when": when,
                        "date": time.strftime("%Y-%m-%d", time.localtime(when)) if when else "",
                        "duration": _seconds(text("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration")),
                        "description": html.unescape(re.sub(r"<[^>]+>", " ", text("description")))[:600]})
                node.clear()
            if len(out) >= 300:
                break
    except ET.ParseError:
        if not out:
            raise ValueError("unreadable feed") from None
    return sorted(out.values(), key=lambda e: -e["when"])


def find_feed(podcast):
    """Adds the podcast's own address."""
    r = json.loads(net.get(f"https://itunes.apple.com/lookup?id={podcast['id']}", 10))
    podcast["feed"] = next((e["feedUrl"] for e in r.get("results", []) if e.get("feedUrl")), "")


def episodes(podcast):
    """A podcast's own address is remembered once it's known, and then Apple isn't needed for it."""
    if podcast.get("feed"):
        try:
            return _feed_episodes(podcast)
        except (OSError, ValueError):
            if podcast in ISRAEL_PODCASTS:
                raise
    r = json.loads(net.get(f"https://itunes.apple.com/lookup?id={podcast['id']}&entity=podcastEpisode&limit=100"))
    podcast["feed"] = next((e["feedUrl"] for e in r.get("results", []) if e.get("feedUrl")), "")
    return [{"kind": "episode", "id": e["trackId"], "name": e.get("trackName", ""), "url": e["episodeUrl"],
             "podcast": podcast["name"], "logo": _big(e.get("artworkUrl600")) or podcast["logo"],
             "date": e.get("releaseDate", "")[:10], "duration": e.get("trackTimeMillis", 0) / 1000,
             "description": re.sub(r"<[^>]+>", " ", e.get("description", ""))[:600]}
            for e in r.get("results", []) if e.get("wrapperType") == "podcastEpisode" and e.get("episodeUrl")]
