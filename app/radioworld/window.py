"""The main window."""
import time
from pathlib import Path

from gi.repository import Adw, Gio, GLib, Gtk, Pango

from . import catalog, custom, theme
from .bars import Bars
from .i18n import country_name, t
from .station_dialog import StationDialog
from .widgets import Chooser, Logo, StationList, in_background, open_dialog


def clock(seconds):
    s = int(max(seconds, 0))
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def icon_button(icon, tip, action, *classes):
    b = Gtk.Button(icon_name=icon, tooltip_text=tip, valign=Gtk.Align.CENTER, css_classes=list(classes) or ["flat", "circular"])
    b.connect("clicked", lambda _b: action())
    return b


class Filter(Gtk.Button):
    """A small button that shows the current choice and opens the list to change it."""

    def __init__(self, what, on_click):
        super().__init__(css_classes=["filter"], hexpand=True)
        self.what = what
        box = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER)
        self.text = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        box.append(self.text)
        box.append(Gtk.Image(icon_name="pan-down-symbolic"))
        self.set_child(box)
        self.connect("clicked", lambda _b: on_click())

    def show_choice(self, text):
        self.text.set_text(text)
        self.set_tooltip_text(f"{self.what}: {text}")
        self.update_property([Gtk.AccessibleProperty.LABEL], [f"{self.what}: {text}"])


def top_of(*widgets):
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_start=12, margin_end=12, margin_top=4, margin_bottom=6)
    for w in widgets:
        box.append(w)
    return box


class RadioPage(Gtk.Box):
    WORLD = "world"

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win, self.player, self.store = win, win.player, win.player.store
        self.turn, self.tag = 0, None
        self.regions, self.genres = [], []
        self.next_part = None  # what to ask for when the list is scrolled to its end
        self.country = Filter(t("country"), self.pick_country)
        self.region = Filter(t("region"), self.pick_region)
        self.region.set_visible(False)
        self.genre = Filter(t("genre"), self.pick_genre)
        self.search = Gtk.SearchEntry(placeholder_text=t("search_stations"), search_delay=400)
        self.search.connect("search-changed", lambda _s: self.load())
        filters = Gtk.Box(spacing=6, homogeneous=True)
        for w in (self.country, self.region, self.genre):
            filters.append(w)
        self.list = StationList(self.player, self._open, self.load, on_end=self.more)
        self.append(top_of(self.search, filters))
        self.append(self.list)
        self._labels()
        self.load_regions()
        self.load()

    @property
    def world(self):
        return self.store.get("scope") == self.WORLD

    def _labels(self):
        self.country.show_choice(t("worldwide") if self.world else country_name(self.store.get("country")))
        region = self.store.get("region")
        self.region.show_choice(region["label"] if region else t("whole_country"))
        self.region.set_visible(bool(self.regions) and not self.world)
        self.genre.show_choice(next((label for v, label in self.genres if v == self.tag), self.tag) if self.tag else t("all_genres"))

    def pick_country(self):
        rows = sorted(((c, country_name(c), "") for c in catalog.COUNTRIES), key=lambda r: GLib.utf8_collate_key(r[1], -1))
        open_dialog(Chooser(t("country"), [(self.WORLD, t("worldwide"), "")] + rows, self.set_country), self.win)

    def set_country(self, code):
        self.store.set("scope", self.WORLD if code == self.WORLD else "country")
        if code not in (self.WORLD, self.store.get("country")):
            self.store.set("country", code)
            self.store.set("region", None)
            self.regions = []
            self.load_regions()
            self.win.retheme()
        self.tag = None
        self.load()

    def pick_region(self):
        rows = [(None, t("whole_country"), "")] + [(r, r["label"], str(r["count"])) for r in self.regions]

        def picked(r):
            self.store.set("region", r)
            self.tag = None
            self.load()
        open_dialog(Chooser(t("choose_region"), rows, picked), self.win)

    def pick_genre(self):
        def picked(tag):
            self.tag = tag
            self.load()
        open_dialog(Chooser(t("genre"), [(None, t("all_genres"), "")] + [(v, label, "") for v, label in self.genres], picked), self.win)

    def load_regions(self):
        code = self.store.get("country")

        def done(found, _error):
            if code == self.store.get("country"):
                self.regions = found or []
                self._labels()
        in_background(lambda: catalog.regions(code), done)

    def load(self):
        self.turn += 1
        turn = self.turn
        world, region = self.world, self.store.get("region")
        cc = None if world else self.store.get("country")
        states = region["names"] if region and not world else None
        name, tag = self.search.get_text().strip() or None, self.tag
        self.list.set_visible_child_name("loading")
        self.next_part = None
        self._labels()

        def done(items, error):
            if turn != self.turn:
                return
            if error:
                print("stations:", error)
                self.list.set_visible_child_name("failed")
                return
            if not tag:
                self.genres = catalog.genres(cc, items)
                if name:  # the user's own stations can be found here too
                    items = [s for s in self.store.custom if name.lower() in s["name"].lower()] + items
            self.next_part = (cc, states, tag, name, catalog.PART)
            self.list.fill(items)
        in_background(lambda: catalog.stations(cc, states, tag, name), done)

    def more(self):
        if not self.next_part:
            return
        (*what, offset), self.next_part = self.next_part, None
        turn = self.turn

        def done(items, error):
            if turn != self.turn:
                return
            if error:  # scrolling on tries this part again
                print("more stations:", error)
                self.next_part = (*what, offset)
                return
            if not items:
                return
            have = {s["uuid"] for s in self.list.items} | {s["url"] for s in self.list.items}
            self.list.extend([s for s in items if s["uuid"] not in have and s["url"] not in have])
            self.next_part = (*what, offset + catalog.PART)
        in_background(lambda: catalog.stations(*what, offset=offset), done)

    def _open(self, station):
        self.player.play(station, self.list.items)
        self.win.show_player()


class PodcastPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win, self.player, self.turn, self.genre, self.loaded = win, win.player, 0, None, None
        self.genres = []
        self.search = Gtk.SearchEntry(placeholder_text=t("search_podcasts"), search_delay=400)
        self.search.connect("search-changed", lambda _s: self.load())
        self.topic = Filter(t("genre"), self.pick_genre)
        self.list = StationList(self.player, win.open_podcast, self.load)
        self.append(top_of(self.search, self.topic))
        self.append(self.list)
        self.connect("map", lambda _w: self.loaded != self.player.store.get("country") and self.load())

    def pick_genre(self):
        def picked(genre):
            self.genre = genre
            self.search.set_text("")
            self.load()
        open_dialog(Chooser(t("genre"), [(None, t("top_charts"), "")] + [(v, label, "") for v, label in self.genres], picked), self.win)

    def load(self):
        self.turn += 1
        cc = self.player.store.get("country")
        if cc != self.loaded:  # Israel has its own topics
            self.loaded, self.genre, self.genres = cc, None, catalog.podcast_genres(cc)
        turn, term, genre = self.turn, self.search.get_text().strip(), self.genre
        self.topic.show_choice(dict(self.genres).get(genre, t("top_charts")))
        self.list.set_visible_child_name("loading")

        def done(items, error):
            if turn != self.turn:
                return
            if error:
                print("podcasts:", error)
                self.loaded = None
                self.list.set_visible_child_name("failed")
            else:
                self.list.fill(items)
        in_background(lambda: catalog.search_podcasts(term, cc) if term else catalog.podcasts(cc, genre), done)


class FavoritesPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, margin_top=6)
        self.win, self.player, self.shown = win, win.player, None
        self.grid = StationList(self.player, self._open,
                                buttons=[("rw-heart-symbolic", "a11y_unfavorite", self.player.toggle_favorite)])
        self.grid.empty.set_properties(icon_name="rw-heart-outline-symbolic", title=t("tab_favorites"), description=t("favorite_hint"))
        self.append(self.grid)
        self.player.connect("changed", lambda _p: self.refresh())
        self.refresh()

    def refresh(self):
        items = self.player.store.favorites
        if items != self.shown:
            self.shown = list(items)
            self.grid.fill(sorted(items, key=lambda i: i["kind"] != "station"), stay=True)

    def _open(self, item):
        if item["kind"] == "podcast":
            self.win.open_podcast(item)
        else:
            self.player.play(item, [i for i in self.grid.items if i["kind"] == "station"])
            self.win.show_player()


class MyStationsPage(Gtk.Box):
    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, margin_top=6)
        self.win, self.player, self.store = win, win.player, win.player.store
        bar = []
        for icon, text, action in (("list-add-symbolic", "add_station", self.add), ("document-open-symbolic", "import_file", self.import_file)):
            b = Gtk.Button(child=Adw.ButtonContent(icon_name=icon, label=t(text)))
            b.connect("clicked", lambda _b, act=action: act())
            bar.append(b)
        self.grid = StationList(self.player, self._open, buttons=[("document-edit-symbolic", "edit", self.edit),
                                                                  ("user-trash-symbolic", "rec_delete", self.remove)])
        self.grid.empty.set_properties(icon_name="rw-radio-symbolic", title=t("tab_mine"), description=t("add_hint"))
        self.append(top_of(*bar))
        self.append(self.grid)
        self.refresh()

    def _open(self, station):
        self.player.play(station, self.grid.items)
        self.win.show_player()

    def refresh(self):
        self.grid.fill(self.store.custom, stay=True)

    def _changed(self, _station=None):
        self.refresh()
        self.player.emit("changed")

    def add(self):
        open_dialog(StationDialog(self.player, self._changed), self.win)

    def edit(self, station):
        open_dialog(StationDialog(self.player, self._changed, station), self.win)

    def remove(self, station):
        before = {k: list(self.store.get(k, [])) for k in ("custom", "favorites")}
        self.store.remove_custom(station)
        self._changed()

        def undo():
            for k, v in before.items():
                self.store.set(k, v)
            self._changed()
        self.win.toast(t("removed", station["name"]), t("undo"), undo)

    def import_file(self):
        kinds = Gtk.FileFilter(name=t("playlists"), suffixes=["m3u", "m3u8", "pls", "xspf"])
        filters = Gio.ListStore(item_type=Gtk.FileFilter)
        filters.append(kinds)
        dialog = Gtk.FileDialog(title=t("import_file"), filters=filters, default_filter=kinds)

        def chosen(dialog, result):
            try:
                file = dialog.open_finish(result)
                ok, data, _ = file.load_contents(None)
            except GLib.Error as e:
                if not e.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED):
                    self.win.toast(e.message)
                return
            self.import_text(data)
        dialog.open(self.win, None, chosen)

    def import_text(self, data):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
        have = {s["url"] for s in self.store.custom}
        new = []
        if "#EXT-X-" not in text:  # that would be one stream's own playlist, not a list of stations
            for name, url in custom.parse_playlist(text)[:2000]:
                if url not in have:
                    have.add(url)
                    new.append(custom.station(name or custom.name_from(url), url))
        if new:
            self.store.set("custom", self.store.custom + new)
            self._changed()
        self.win.toast(t("import_done", len(new)) if new else t("import_none"))


class EpisodesPage(Adw.NavigationPage):
    def __init__(self, win, podcast):
        super().__init__(title=podcast["name"])
        self.player, self.podcast = win.player, podcast
        self.stack = Gtk.Stack()
        self.stack.add_named(Adw.Spinner(halign=Gtk.Align.CENTER, width_request=48, height_request=48), "loading")
        self.list = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START,
                                margin_start=12, margin_end=12, margin_top=4, margin_bottom=12)
        self.list.connect("row-activated", lambda _l, row: (self.player.play(row.episode, self.episodes), win.show_player()))
        self.stack.add_named(Gtk.ScrolledWindow(child=self.list, hscrollbar_policy=Gtk.PolicyType.NEVER), "list")
        self.message = Adw.StatusPage(icon_name="rw-podcast-symbolic")
        self.stack.add_named(self.message, "message")
        header = Adw.HeaderBar(show_end_title_buttons=False)
        self.win = win
        win.header_buttons(header)
        self.heart = icon_button("rw-heart-outline-symbolic", t("a11y_favorite"), lambda: self.player.toggle_favorite(podcast), "flat")
        header.pack_end(self.heart)
        view = Adw.ToolbarView(content=self.stack)
        view.add_top_bar(header)
        self.set_child(view)
        handler = self.player.connect("changed", lambda _p: self._refresh())

        def left(_page):
            self.player.disconnect(handler)
            if header in win.collapsed_headers:
                win.collapsed_headers.remove(header)
        self.connect("hidden", left)
        self._refresh()
        in_background(lambda: catalog.episodes(podcast), self._loaded)

    def _refresh(self):
        liked = self.player.store.is_favorite(self.podcast)
        self.heart.set_icon_name("rw-heart-symbolic" if liked else "rw-heart-outline-symbolic")
        self.heart.set_tooltip_text(t("a11y_unfavorite") if liked else t("a11y_favorite"))

    def _loaded(self, episodes, error):
        if not episodes:
            self.message.set_title(t("load_failed") if error else t("no_episodes"))
            self.stack.set_visible_child_name("message")
            return
        self.episodes = episodes
        self.player.remember_feed(self.podcast)
        for e in episodes:
            detail = " · ".join(x for x in (e["date"], clock(e["duration"]) if e["duration"] else "") if x)
            row = Adw.ActionRow(title=GLib.markup_escape_text(e["name"]), subtitle=detail, activatable=True, title_lines=2)
            row.set_tooltip_text(e["description"].strip() or None)
            row.add_suffix(Gtk.Image(icon_name="media-playback-start-symbolic"))
            row.episode = e
            self.list.append(row)
        self.stack.set_visible_child_name("list")


class NowPlaying(Gtk.Box):
    """The big side of the window: what's playing, and the controls."""

    def __init__(self, win):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, css_classes=["hero"])
        self.win, self.player = win, win.player
        p = self.player
        self.header = Adw.HeaderBar(css_classes=["flat"], show_title=False, show_start_title_buttons=False)
        self.append(self.header)
        center = lambda *classes, **k: Gtk.Label(justify=Gtk.Justification.CENTER, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                                 ellipsize=Pango.EllipsizeMode.END, css_classes=list(classes), **k)
        self.logo = Logo(240, on_color=theme.tint)
        self.station = center("station", lines=2)
        self.about = center("dim-label", lines=1)
        self.live = Gtk.Label(label="● " + t("live"), css_classes=["live-dot"])
        self.song = center("song", lines=3, selectable=True, focusable=False)
        self.artist = center("artist", lines=2, selectable=True, focusable=False)
        self.state = center("dim-label", lines=2)

        self.heart = icon_button("rw-heart-outline-symbolic", t("a11y_favorite"), p.toggle_favorite)
        self.prev = icon_button("media-skip-backward-symbolic", t("a11y_prev"), lambda: p.skip(-1))
        self.next = icon_button("media-skip-forward-symbolic", t("a11y_next"), lambda: p.skip(1))
        self.back = icon_button("media-seek-backward-symbolic", t("a11y_back_30"), lambda: p.seek_to(p.position - 30))
        self.forward = icon_button("media-seek-forward-symbolic", t("a11y_forward_30"), lambda: p.seek_to(p.position + 30))
        self.play = icon_button("media-playback-start-symbolic", t("a11y_play"), p.toggle, "circular", "suggested-action", "play-button")
        self.spinner = Adw.Spinner()
        self.sleep = Gtk.MenuButton(icon_name="alarm-symbolic", tooltip_text=t("sleep_timer"), valign=Gtk.Align.CENTER,
                                    css_classes=["flat", "circular"], menu_model=self._sleep_menu())
        buttons = Gtk.Box(spacing=14, halign=Gtk.Align.CENTER, margin_top=10)
        for w in (self.heart, self.prev, self.back, self.play, self.forward, self.next, self.sleep):
            buttons.append(w)

        self.seek = Gtk.Scale(hexpand=True, adjustment=Gtk.Adjustment(lower=0, upper=1, step_increment=10, page_increment=30))
        self.seek.connect("change-value", self._seeked)
        self.elapsed, self.total = (Gtk.Label(css_classes=["caption", "numeric"]) for _ in "ab")
        self.times = Gtk.Box(spacing=8, visible=False)
        for w in (self.elapsed, self.seek, self.total):
            self.times.append(w)

        self.volume = Gtk.Scale(hexpand=True, adjustment=Gtk.Adjustment(lower=0, upper=1, step_increment=0.05, page_increment=0.2),
                                tooltip_text=t("volume"))
        self.volume.update_property([Gtk.AccessibleProperty.LABEL], [t("volume")])
        self.volume.set_value(p.volume)
        self.volume.connect("value-changed", lambda b: abs(b.get_value() - p.volume) > 0.001 and p.set_volume(b.get_value()))
        loud = Gtk.Box(spacing=4, halign=Gtk.Align.CENTER, width_request=220)
        loud.append(Gtk.Image(icon_name="audio-volume-high-symbolic", css_classes=["dim-label"]))
        loud.append(self.volume)

        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_top=10)
        self.gap = Gtk.Box(height_request=10)
        for w in (self.station, self.about, self.live, self.gap, self.song, self.artist, self.state):
            words.append(w)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, vexpand=True,
                       margin_start=24, margin_end=24, margin_bottom=32)
        self.bars = Bars(p)
        for w in (self.logo, words, self.bars, self.times, buttons, loud):
            body.append(w)
        if win.app.donate_url:
            inside = Gtk.Box(spacing=8)
            inside.append(Gtk.Label(label=t("support_us")))
            inside.append(Gtk.Image(icon_name="rw-heart-symbolic", css_classes=["red-heart"]))
            body.append(Gtk.Button(child=inside, halign=Gtk.Align.CENTER, css_classes=["pill", "support"], action_name="app.donate"))
        self.stack = Gtk.Stack(vexpand=True)
        self.stack.add_named(Gtk.ScrolledWindow(child=Adw.Clamp(child=body, maximum_size=560), hscrollbar_policy=Gtk.PolicyType.NEVER), "player")
        self.stack.add_named(Adw.StatusPage(icon_name="rw-radio-symbolic", title="Radio Planet", description=t("pick_station")), "empty")
        self.append(self.stack)
        self.seek_to, self.seek_timer = 0, 0
        p.connect("changed", lambda _p: self.refresh())
        p.connect("tick", lambda _p: self.tick())
        self.refresh()

    @staticmethod
    def _sleep_menu():
        menu = Gio.Menu()
        for minutes in (0, 15, 30, 45, 60, 90, 120):
            menu.append(t("sleep_minutes", minutes) if minutes else t("sleep_off"), f"app.sleep({minutes})")
        return menu

    def _seeked(self, _scale, _scroll, value):
        # Dragging sends many changes; jump once it settles.
        self.seek_to = value
        if self.seek_timer:
            GLib.source_remove(self.seek_timer)

        def go():
            self.seek_timer = 0
            self.player.seek_to(self.seek_to)
            return False
        self.seek_timer = GLib.timeout_add(200, go)
        return False

    def refresh(self):
        p = self.player
        item = p.item or p.store.get("last")
        self.stack.set_visible_child_name("player" if item else "empty")
        if not item:
            return
        station = item["kind"] == "station"
        about = catalog.subtitle(item) if station else item["date"]
        song, artist = p.song if station else (item["name"], "")
        status = {"connecting": t("buffering"), "error": t("play_failed")}.get(p.status, "")
        self.logo.set_logo(item["name"], item["logo"])
        for label, text in ((self.station, item["name"] if station else item["podcast"]), (self.about, about),
                            (self.song, song), (self.artist, artist), (self.state, status)):
            if label.get_text() != text:
                label.set_text(text)
            label.set_visible(bool(text))
        self.gap.set_visible(bool(song))
        self.live.set_visible(station and p.status == "playing")
        show_play(self.play, self.spinner, p, station)
        show_heart(self.heart, station and p.store.is_favorite(item))
        self.heart.set_visible(station)
        for b in (self.prev, self.next):
            b.set_visible(len(p.queue) > 1)
        self.prev.set_tooltip_text(t("a11y_prev") if station else t("a11y_prev_episode"))
        self.next.set_tooltip_text(t("a11y_next") if station else t("a11y_next_episode"))
        for b in (self.back, self.forward):
            b.set_visible(not station)
        self.tick()

    def tick(self):
        p = self.player
        length = p.duration
        self.times.set_visible(length > 0)
        if length and not self.seek_timer:
            self.seek.get_adjustment().set_upper(length)
            self.seek.set_value(p.position)
            self.elapsed.set_text(clock(p.position))
            self.total.set_text(clock(length))
        if abs(self.volume.get_value() - p.volume) > 0.001:
            self.volume.set_value(p.volume)
        left = p.sleep_at and p.sleep_at - time.monotonic()
        (self.sleep.add_css_class if left else self.sleep.remove_css_class)("accent")
        self.sleep.set_tooltip_text(t("sleep_left", clock(left)) if left else t("sleep_timer"))


def show_play(button, spinner, p, station):
    on = p.status in ("playing", "connecting")
    if p.status == "connecting":
        button.set_child(spinner)
    else:
        stop = "media-playback-stop-symbolic" if station else "media-playback-pause-symbolic"
        button.set_icon_name(stop if on else "media-playback-start-symbolic")
    button.set_tooltip_text((t("rec_stop") if station else t("a11y_pause")) if on else t("a11y_play"))


def show_heart(button, liked):
    button.set_icon_name("rw-heart-symbolic" if liked else "rw-heart-outline-symbolic")
    button.set_tooltip_text(t("a11y_unfavorite") if liked else t("a11y_favorite"))


class MiniBar(Gtk.Box):
    """In a narrow window, where the list covers the player: what's playing, under the list."""

    def __init__(self, win):
        super().__init__(spacing=12, css_classes=["mini-bar"], visible=False)
        self.player, self.wanted = win.player, False
        self.logo = Logo(40)
        self.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["heading"])
        self.sub = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption"])
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        text.append(self.name)
        text.append(self.sub)
        inside = Gtk.Box(spacing=12)
        inside.append(self.logo)
        inside.append(text)
        opener = Gtk.Button(child=inside, hexpand=True, css_classes=["flat"], tooltip_text=t("a11y_open_player"))
        opener.connect("clicked", lambda _b: win.show_player())
        self.play = icon_button("media-playback-start-symbolic", t("a11y_play"), self.player.toggle, "circular", "suggested-action")
        self.spinner = Adw.Spinner()
        self.append(opener)
        self.append(self.play)
        self.player.connect("changed", lambda _p: self.refresh())

    def refresh(self):
        p = self.player
        item = p.item or p.store.get("last")
        self.set_visible(self.wanted and bool(item))
        if item:
            station = item["kind"] == "station"
            self.logo.set_logo(item["name"], item["logo"])
            self.name.set_text(item["name"])
            self.sub.set_text(" · ".join(x for x in p.song if x) or (catalog.subtitle(item) if station else item["podcast"]))
            show_play(self.play, self.spinner, p, station)


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, default_width=app.store.get("width", 1080), default_height=app.store.get("height", 720),
                         width_request=360, height_request=420)
        self.app, self.player = app, app.player
        Gtk.IconTheme.get_for_display(self.get_display()).add_search_path(str(Path(__file__).parent.parent / "data/icons"))
        self.retheme()
        self.set_title("Radio Planet")

        self.pages = Adw.ViewStack(hhomogeneous=False)
        self.radio, self.podcasts = RadioPage(self), PodcastPage(self)
        self.favorites, self.mine = FavoritesPage(self), MyStationsPage(self)
        for page, name, title, icon in ((self.radio, "radio", "tab_radio", "rw-radio-symbolic"),
                                        (self.podcasts, "podcasts", "tab_podcasts", "rw-podcast-symbolic"),
                                        (self.favorites, "favorites", "tab_favorites", "rw-heart-symbolic"),
                                        (self.mine, "mine", "tab_mine", "list-add-symbolic")):
            self.pages.add_titled_with_icon(page, name, t(title), icon)
        self.collapsed_headers = []
        header = Adw.HeaderBar(title_widget=Adw.WindowTitle(title="Radio Planet"), show_end_title_buttons=False)
        menu = Gio.Menu()
        menu.append(t("settings"), "app.preferences")
        if app.donate_url:
            menu.append(t("donate"), "app.donate")
        menu.append(t("about"), "app.about")
        menu.append(t("quit"), "app.quit")
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu, primary=True, tooltip_text=t("menu")))
        tabs = Adw.ViewSwitcherBar(stack=self.pages, reveal=True)
        main = Adw.ToolbarView(content=self.pages)
        main.add_top_bar(header)
        main.add_bottom_bar(tabs)
        self.nav = Adw.NavigationView()
        self.nav.add(Adw.NavigationPage(child=main, title="Radio Planet", tag="main"))
        self.mini = MiniBar(self)
        side = Adw.ToolbarView(content=self.nav)
        side.add_bottom_bar(self.mini)

        self.now = NowPlaying(self)
        self.split = Adw.NavigationSplitView(
            sidebar=Adw.NavigationPage(child=side, title="Radio Planet"), content=Adw.NavigationPage(child=self.now, title=t("a11y_now_playing")),
            min_sidebar_width=330, max_sidebar_width=400, sidebar_width_fraction=0.36)
        self.split.connect("notify::collapsed", lambda *_: self._collapsed())
        self.toasts = Adw.ToastOverlay(child=self.split)
        self.set_content(self.toasts)
        self.header_buttons(header)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 680sp"))
        narrow.add_setter(self.split, "collapsed", True)
        self.add_breakpoint(narrow)
        short = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-height: 620sp"))
        short.connect("apply", lambda _b: self.now.logo.resize(130))
        short.connect("unapply", lambda _b: self.now.logo.resize(240))
        self.add_breakpoint(short)

        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._key)
        self.add_controller(keys)
        self.player.connect("message", lambda _p, text: self.toast(text))
        Adw.StyleManager.get_default().connect("notify::dark", lambda *_: self.retheme() if app.store.get("theme", "auto") == "auto" else None)

    def header_buttons(self, header):
        """The close button sits on the player's side, so the list's headers show it only when they're alone."""
        self.collapsed_headers.append(header)
        header.set_show_end_title_buttons(self.split.get_collapsed() if hasattr(self, "split") else False)

    def _collapsed(self):
        alone = self.split.get_collapsed()
        for header in self.collapsed_headers:
            header.set_show_end_title_buttons(alone)
        self.mini.wanted = alone
        self.mini.refresh()

    def show_player(self):
        self.split.set_show_content(True)

    def retheme(self):
        theme.apply(self.app.store.get("theme", "auto"), self.app.store.get("country"))

    def toast(self, text, button=None, action=None):
        toast = Adw.Toast(title=GLib.markup_escape_text(text), timeout=5)
        if button:
            toast.set_button_label(button)
            toast.connect("button-clicked", lambda _t: action())
        self.toasts.add_toast(toast)

    def open_podcast(self, podcast):
        self.nav.push(EpisodesPage(self, podcast))

    def focus_search(self):
        self.split.set_show_content(False)
        page = self.pages.get_visible_child()
        if not hasattr(page, "search"):
            self.pages.set_visible_child(self.radio)
            page = self.radio
        page.search.grab_focus()

    def _key(self, _c, key, _code, _state):
        if key == 0x20 and not isinstance(self.get_focus(), (Gtk.Text, Gtk.Button, Gtk.ToggleButton)):
            self.player.toggle()
            return True
        return False

    def remember_size(self):
        self.app.store.set("width", self.get_width())
        self.app.store.set("height", self.get_height())

    def do_close_request(self):
        self.app.quit_all()
        return True
