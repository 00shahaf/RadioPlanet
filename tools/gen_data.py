#!/usr/bin/env python3
"""Makes the station lists of both programs from tools/stations.json.gz. Run by build.sh.
Countries, flag colors, translations and Israel's stations come from the author's Android apps; where those projects
aren't there, the copies in this repository are used."""
import base64, gzip, json, re, shutil, sqlite3, subprocess, sys, unicodedata, uuid
import xml.etree.ElementTree as ET
from pathlib import Path

here = Path(__file__).resolve().parents[1]
root = here.parent
src = root / "app/src/main"
kt = src / "java/com/radioworld/myapp/data"
out = here / "app/radioworld"


def table(name):
    text = (kt / name).read_text(encoding="utf-8")
    return [l.strip().split("|") for l in re.search(r'TABLE = """(.*?)"""', text, re.S)[1].splitlines() if l.strip()]


dump = lambda n, o: (out / n).write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


# Android folder name -> language tag ("pt-rPT" -> "pt_PT", "b+sr+Latn" -> "sr@latin", "in" -> "id").
def tag(folder):
    t = folder.removeprefix("values").removeprefix("-") or "en"
    return {"in": "id", "b+sr+Latn": "sr@latin"}.get(t, t.replace("-r", "_"))


# Israel comes from its own app, Sabres (stations, podcasts, logos). Without that project, the last copy is kept.
sabres = root.parent / "Radio/app/src/main"


def kotlin_calls(text, name):
    """The arguments of every Name(...) line, strings unquoted."""
    for line in re.findall(rf"^\s+{name}\((.*)\),\s*$", text, re.M):
        yield [json.loads(a) if a.startswith('"') else a for a in re.findall(r'"(?:[^"\\]|\\.)*"|[^,\s][^,]*', line)]


def picture(resource):
    """Copies a bundled picture at the size the app shows; returns its address inside the app."""
    name = resource.rpartition(".")[2]
    found = next((sabres / "res/drawable-nodpi").glob(name + ".*"), None)
    if not found:
        return ""
    target = out / "pictures" / f"{name}.png"
    if not target.exists() or target.stat().st_mtime < found.stat().st_mtime:
        target.parent.mkdir(exist_ok=True)
        subprocess.run(["magick", found, "-resize", "256x256>", "-strip", "-colors", "256", f"PNG8:{target}"], check=True)
    return f"app:{target.name}"


def israel():
    data = sabres / "java/com/radioil/myapp/data"
    text = (data / "Stations.kt").read_text(encoding="utf-8")
    backups = {k: re.findall(r'"([^"]+)"', v) for k, v in re.findall(r'^\s+"(\w+)" to listOf\((.*)\),\s*$', text, re.M)}
    stations = [{"id": a[0], "name": a[1], "nameEn": a[2], "urls": [a[4], *backups.get(a[0], [])],
                 "category": a[5].rpartition(".")[2].lower(), "desc": a[7], "descEn": a[8], "logo": picture(a[9])}
                for a in kotlin_calls(text, "Station")]
    podcasts = [{"id": int(a[0]), "name": a[1], "author": a[2], "feed": a[3], "category": a[4].rpartition(".")[2].lower(),
                 "logo": picture(a[5])}
                for a in kotlin_calls((data / "Podcasts.kt").read_text(encoding="utf-8"), "Podcast")]
    labels = {}
    for lang, folder in (("he", "values"), ("en", "values-en")):
        rows = ET.parse(sabres / f"res/{folder}/strings.xml").getroot().iter("string")
        labels[lang] = {r.get("name"): r.text for r in rows if re.match(r"p?cat_(?!all)", r.get("name"))}
    order = lambda name, file: [x.strip().lower() for x in re.search(rf"enum class {name} \{{(.*?)\}}", (data / file).read_text())[1].split(",")]
    assert len(stations) == len(re.findall(r"^\s+Station\(", text, re.M)) and all(s["urls"][0].startswith("http") for s in stations)
    return {"stations": stations, "podcasts": podcasts, "labels": labels,
            "categories": order("Category", "Station.kt"), "podcastCategories": order("PodcastCategory", "Podcast.kt")}


if src.exists():  # the Android app's project next to this one; without it, the last copies are kept
    flags = {r[0]: r[1:] for r in table("FlagColors.kt")}
    countries = {c: {"lang": lang, "app": name, "flag": flags.get(c)} for c, lang, name in table("Countries.kt")}
    countries["IL"] = {"lang": "he", "app": "רדיו ישראלי סברס", "flag": ["FFFFFF", "0038B8", "0038B8", "0038B8"]}
    strings = {}
    for f in sorted(src.glob("res/values*/strings.xml")):
        d = {}
        for s in ET.parse(f).getroot().iter("string"):
            text = "".join(s.itertext()).strip().strip('"')
            text = re.sub(r"\\(['\"@?])", r"\1", text).replace("\\n", "\n")
            d[s.get("name")] = re.sub(r"%(\d\$)?[sd]", "%s", text)
        strings[tag(f.parent.name)] = d
    used = set(re.findall(r"""\bt\(\s*["'](\w+)["']""", "".join(p.read_text() for p in out.glob("*.py"))))
    used -= {"genre_", "cat_", "pcat_"}
    used |= strings["en"].keys() & set(re.findall(r"""["'](\w+)["']""", "".join(p.read_text() for p in out.glob("*.py"))))
    used |= {k for k in strings["en"] if k.startswith("genre_")}
    missing = used - strings["en"].keys()
    own = set(re.findall(r'^    "(\w+)":', (out / "i18n.py").read_text(), re.M)) if (out / "i18n.py").exists() else set()
    if missing - own:
        sys.exit(f"Unknown text keys: {missing - own}")
    strings = {lang: {k: v for k, v in d.items() if k in used} for lang, d in strings.items()}

    dump("countries.json", countries)
    dump("strings.json", strings)
    shutil.copy(src / "assets/extra_stations.json", here / "tools")
if sabres.exists():
    il = israel()
    dump("israel.json", il)
    print(f"Israel: {len(il['stations'])} stations, {len(il['podcasts'])} podcasts")
countries = json.loads((out / "countries.json").read_text(encoding="utf-8"))

# ---- every station: the saved copy of the directory, with our additions at their places
fold = lambda s: "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
bare = lambda s: "".join(c for c in fold(s) if c.isalnum())
address = lambda u: u.partition("://")[2].partition("?")[0].rstrip("/").lower()


def all_stations():
    """[id, name, url, logo, tags, country, region, web site], most listened first."""
    by_country, seen = {}, set()
    rows = json.loads(gzip.decompress((here / "tools/stations.json.gz").read_bytes()))
    for *row, clicks, votes in sorted(rows, key=lambda r: (-r[8], -r[9], r[0])):
        place = (row[5], row[2])  # the same stream listed twice in a country
        if row[5] != "IL" and place not in seen:  # Israel's stations come from Sabres
            seen.add(place)
            by_country.setdefault(row[5], []).append(((-clicks, -votes), row))
    extra = json.loads((here / "tools/extra_stations.json").read_text(encoding="utf-8"))["stations"]
    for e in sorted(extra, key=lambda e: e.get("rank", 1 << 30)):
        own = by_country.setdefault(e["country"].upper(), [])
        if not any(address(r[2]) == address(e["url"]) or bare(r[1]) == bare(e["name"]) for _, r in own):
            at = min(e.get("rank", 1 << 30), len(own))
            near = own[at][0] if at < len(own) else own[-1][0] if own else (0, 0)
            own.insert(at, (near, [e["id"], " ".join(e["name"].split()), e["url"], e.get("favicon", ""), [t.lower() for t in e.get("tags", [])],
                                   e["country"].upper(), e.get("state", ""), ""]))
    return [row for _, row in sorted((x for own in by_country.values() for x in own), key=lambda x: x[0])]


everything = all_stations()
(out / "extra_stations.json").unlink(missing_ok=True)
(out / "stations.db").unlink(missing_ok=True)
db = sqlite3.connect(out / "stations.db")
# "words" is the name without capitals and accents, for searching. Rows are numbered by popularity.
db.execute("CREATE TABLE stations (place INTEGER PRIMARY KEY, uuid, name, words, url, logo, tags, cc, state, site)")
db.executemany("INSERT INTO stations VALUES (?,?,?,?,?,?,?,?,?,?)",
               ((i, r[0], r[1], fold(r[1]), r[2], r[3], "," + ",".join(r[4]) + "," if r[4] else "", r[5], r[6], r[7]) for i, r in enumerate(everything)))
db.execute("CREATE INDEX by_country ON stations (cc, place)")
db.commit()
db.execute("VACUUM")
db.close()
print(f"{len(everything)} stations, and Israel's")
print(f"{len(countries)} countries")

# ---- the widget has its own copy of everything, so it works without the app
box = here / "widget/contents"
names = {r["alpha_2"]: (r.get("common_name") or r["name"]).split(", ")[0]
         for r in json.loads(Path("/usr/share/iso-codes/json/iso_3166-1.json").read_text())["3166-1"]}
names |= {"XK": "Kosovo", "CD": "DR Congo", "CG": "Congo", "KP": "North Korea", "KR": "South Korea", "RU": "Russia",
          "FM": "Micronesia", "PS": "Palestine", "LA": "Laos", "BN": "Brunei"}
il = json.loads((out / "israel.json").read_text(encoding="utf-8"))
data = {
    "countries": sorted(([c, names[c]] for c in countries), key=lambda r: r[1]),
    "israel": [{"uuid": "il-" + s["id"], "cc": "IL", "he": s["name"], "name": s["nameEn"] or s["name"], "url": s["urls"][0], "backups": s["urls"][1:],
                "logo": s["logo"].replace("app:", "../pictures/"), "about": s["descEn"], "aboutHe": s["desc"]} for s in il["stations"]],
}
(box / "code").mkdir(parents=True, exist_ok=True)
(box / "code/data.js").write_text(".pragma library\n// Generated by tools/gen_data.py\n" + "".join(
    f"var {k} = {json.dumps(v, ensure_ascii=False, separators=(',', ':'))};\n" for k, v in data.items()), encoding="utf-8")

# Its stations: one file for each country, so that only the country on screen takes memory; the most listened ones of the
# whole world; and "all", which reads every country's file, for searching the world.
lists = box / "code/stations"
shutil.rmtree(lists, ignore_errors=True)
lists.mkdir()


everything_at = list(enumerate(everything))


def line(place, r, whose=False):
    code = "~" + r[0] if r[0].startswith("x-") else base64.urlsafe_b64encode(uuid.UUID(r[0]).bytes).decode().rstrip("=")
    return "\t".join([str(place), code, r[1], r[2], r[3], " · ".join(r[4][:3]) or r[6]] + ([r[5]] if whose else []))


def station_file(name, rows, cc):
    text = lambda lines: json.dumps("\n".join(lines), ensure_ascii=False).replace("\u2028", " ").replace("\u2029", " ")
    (lists / f"{name}.mjs").write_text(
        f'import {{ serve }} from "../find.mjs";\nexport const cc = "{cc}", names = {text(fold(r[1]) for _, r in rows)},\n'
        f"rows = {text(line(*x, name == "top") for x in rows)};\nserve([{{ cc, names, rows }}]);\n", encoding="utf-8")


groups = {}
for x in everything_at:
    groups.setdefault(x[1][5] if re.fullmatch("[A-Z]{2}", x[1][5]) else "", []).append(x)
for cc, rows in groups.items():
    station_file(cc or "none", rows, cc)
station_file("top", everything_at[:1000], "")
for cc in countries:
    if cc not in groups and cc != "IL":
        station_file(cc, [], cc)
files = sorted(f.stem for f in lists.glob("*.mjs") if f.stem != "top")
(lists / "all.mjs").write_text('import { serve } from "../find.mjs";\n' + "".join(f'import * as c{i} from "./{f}.mjs";\n' for i, f in enumerate(files))
                               + "serve([" + ", ".join(f"c{i}" for i in range(len(files))) + "]);\n", encoding="utf-8")
shutil.rmtree(box / "pictures", ignore_errors=True)
(box / "pictures").mkdir()
for s in il["stations"]:
    if s["logo"]:
        name = s["logo"].removeprefix("app:")
        subprocess.run(["magick", out / "pictures" / name, "-resize", "128x128>", "-strip", f"PNG8:{box / 'pictures' / name}"], check=True)
shutil.copy(here / "tools/icon-small.svg", box / "pictures/radio-world.svg")  # without the name, which can't be read in a panel
