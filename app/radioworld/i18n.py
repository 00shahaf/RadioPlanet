"""Interface texts: the Android app's translations (strings.json), plus a few Linux-only texts in English."""
import gettext
import json
import os
from pathlib import Path

HERE = Path(__file__).parent

LINUX_ONLY = {
    "donate": "Support Radio Planet",
    "support_us": "Support us",
    "quit": "Quit",
    "bars": "Bars that move with the music",
    "theme_auto": "Same as the system",
    "theme_night": "Night",
    "theme_lavender": "Lavender",
    "theme_forest": "Forest",
    "theme_cloud": "Cloud",
    "theme_sand": "Sand",
    "theme_rose": "Rose",
    "theme_mint": "Mint",
    "play_failed": "This station isn't answering",
    "favorite_hint": "Click the heart on a station or podcast to add it here.",
    "tab_mine": "My stations",
    "add_station": "Add a station",
    "edit_station": "Edit station",
    "add_hint": "Add stations that aren't in the list: paste a link, or import a playlist file.",
    "add_link": "Link",
    "add_link_help": "A stream, a playlist (.m3u, .pls, .m3u8), or the station's web page.",
    "add_name": "Name",
    "add_logo": "Logo link (optional)",
    "add_find": "Check the link",
    "add_checking": "Checking the link…",
    "add_found": "Found it. Press Listen to make sure it's the right station.",
    "add_not_found": "No stream found at this link. Try the station's direct stream link.",
    "add_anyway": "Save anyway",
    "add_bad_link": "Links start with http:// or https://",
    "add_have": "You already have this station",
    "import_file": "Import a playlist file",
    "import_done": "%s stations added",
    "import_none": "No new stations in this file",
    "playlists": "Playlists",
    "edit": "Edit",
    "removed": "%s removed",
    "undo": "Undo",
    "genre": "Genre",
    "pick_station": "Choose a station from the list",
    "volume": "Volume",
    "menu": "Menu",
}


def _languages():
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            return [x.split(".")[0] for x in os.environ[var].split(":") if x]
    return ["en"]


_all = json.loads((HERE / "strings.json").read_text(encoding="utf-8")) if (HERE / "strings.json").exists() else {}
_chain = []
for _l in _languages():
    _base = _l.split("_")[0].split("@")[0]
    _base = {"no": "nb", "nn": "nb", "tl": "fil"}.get(_base, _base)
    for _c in (_l, _l.split("@")[0], {"zh": "zh_CN"}.get(_base, _base)):
        if _c in _all and _all[_c] not in _chain:
            _chain.append(_all[_c])
    if _base in ("en", "C", "POSIX"):
        break
_chain += [_all.get("en", {}), LINUX_ONLY]
del _all  # the other languages aren't needed


HEBREW = _languages()[0].startswith(("he", "iw"))


def t(key, *args):
    text = next((d[key] for d in _chain if key in d), key)
    for a in args:
        text = text.replace("%s", str(a), 1)
    return text


def _country_names():
    for base in ("/usr/share", "/app/share"):
        p = Path(base, "iso-codes/json/iso_3166-1.json")
        if p.exists():
            rows = json.loads(p.read_text(encoding="utf-8"))["3166-1"]
            tr = gettext.translation("iso_3166-1", f"{base}/locale", fallback=True)
            out = {}
            for r in rows:
                name = r.get("common_name") or r["name"]
                out[r["alpha_2"]] = tr.gettext(name).split(", ")[0]
            if _languages()[0].startswith(("en", "C", "POSIX")):  # shorter than the standard's official names
                out |= {"CD": "DR Congo", "CG": "Congo", "KP": "North Korea", "KR": "South Korea", "RU": "Russia",
                        "FM": "Micronesia", "PS": "Palestine", "LA": "Laos", "BN": "Brunei"}
            out.setdefault("XK", "Kosovo")
            return out
    return {}


_names = _country_names()


def country_name(code):
    return _names.get(code, code)


def system_country():
    """The computer's country: its time zone's, or the one in its language setting."""
    try:
        zone = os.environ.get("TZ") or Path("/etc/timezone").read_text().strip()
    except OSError:
        zone = os.path.realpath("/etc/localtime").partition("zoneinfo/")[2]
    try:
        for line in Path("/usr/share/zoneinfo/zone.tab").read_text().splitlines():
            p = line.split("\t")
            if not line.startswith("#") and p[2] == zone:
                return p[0]
    except (OSError, IndexError):
        pass
    for var in ("LC_ALL", "LANG"):
        region = os.environ.get(var, "").split(".")[0].partition("_")[2]
        if len(region) == 2:
            return region
    return None
