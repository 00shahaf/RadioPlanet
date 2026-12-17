"""Settings, favorites and the last station, in one small JSON file."""
import json
import os
from pathlib import Path

from gi.repository import GLib

from . import catalog, i18n


class Store:
    def __init__(self):
        self.path = Path(GLib.get_user_config_dir()) / "radio-world" / "settings.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        if self.data.get("country") not in catalog.COUNTRIES:
            here = i18n.system_country()
            self.data["country"] = here if here in catalog.COUNTRIES else "US"

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        if self.data.get(key) == value:
            return
        self.data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    @staticmethod
    def key(item):
        return item.get("uuid") or f"podcast:{item['id']}"

    @property
    def favorites(self):
        return self.data.get("favorites", [])

    def is_favorite(self, item):
        return any(self.key(f) == self.key(item) for f in self.favorites)

    @property
    def custom(self):
        """Stations the user added."""
        return self.data.get("custom", [])

    def save_custom(self, station):
        """Adds a station, or replaces the one with the same id (in the favorites too)."""
        swap = lambda items: [station if f.get("uuid") == station["uuid"] else f for f in items]
        known = any(s["uuid"] == station["uuid"] for s in self.custom)
        self.set("custom", swap(self.custom) if known else self.custom + [station])
        self.set("favorites", swap(self.favorites))
        if self.get("last", {}).get("uuid") == station["uuid"]:
            self.set("last", station)

    def remove_custom(self, station):
        keep = lambda items: [f for f in items if f.get("uuid") != station["uuid"]]
        self.set("custom", keep(self.custom))
        self.set("favorites", keep(self.favorites))

    def keep_address(self, item, key, value):
        """A station's newer stream address, or a podcast's own one, in the favorites and the last station."""
        swap = lambda f: {**f, key: value} if f and self.key(f) == self.key(item) else f
        self.set("favorites", [swap(f) for f in self.favorites])
        if item["kind"] == "station":
            self.set("last", swap(self.get("last")))

    def toggle_favorite(self, item):
        rest = [f for f in self.favorites if self.key(f) != self.key(item)]
        self.set("favorites", rest if len(rest) < len(self.favorites) else rest + [item])
