#!/usr/bin/env python3
"""Downloads a fresh copy of the radio-browser.info directory to tools/stations.json.gz, which build.sh puts into both
programs. Run it before a release. Without it (or if the website is gone) builds use the copy that's there."""
import gzip, json, sys, urllib.parse, urllib.request
from pathlib import Path

target = Path(__file__).with_name("stations.json.gz")
for host in ("de1", "de2", "fi1"):
    try:
        req = urllib.request.Request(f"https://{host}.api.radio-browser.info/json/stations/search?hidebroken=true&order=name&limit=1000000",
                                     headers={"User-Agent": "RadioPlanetBuild/1", "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=300) as r:
            body = r.read()
            rows = json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
        break
    except (OSError, ValueError) as e:
        print(host, e)
else:
    sys.exit("The directory can't be reached; the saved copy stays.")

clean = lambda s: " ".join((s or "").split())
out = []
for o in rows:
    url, name = clean(o.get("url_resolved") or o.get("url")), clean(o.get("name"))
    if name and url.lower().startswith(("http://", "https://")) and " " not in url:
        try:
            site = (urllib.parse.urlsplit(o.get("homepage") or "").hostname or "").removeprefix("www.")
        except ValueError:
            site = ""
        logo = clean(o.get("favicon"))
        tags = list(dict.fromkeys(t for x in (o.get("tags") or "").lower().split(",") if 0 < len(t := clean(x)) <= 24))
        out.append([o["stationuuid"], name, url, logo if logo.startswith("http") else "", tags[:12], (o.get("countrycode") or "").upper(),
                    clean(o.get("state")), site, o.get("clickcount") or 0, o.get("votes") or 0])
old = len(json.loads(gzip.decompress(target.read_bytes()))) if target.exists() else 0
if len(out) < max(50_000, old * 0.8):
    sys.exit(f"Only {len(out)} stations came back (the saved copy has {old}); not saved.")
out.sort()
target.write_bytes(gzip.compress(json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
print(f"{len(out)} stations saved (before: {old})")
