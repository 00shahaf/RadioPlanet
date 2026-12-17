"""Pieces the window is built from: logos, the station grid, and the searchable chooser."""
import ctypes
import hashlib
import os
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk, Pango

from . import catalog, net
from .i18n import t

_pool = ThreadPoolExecutor(4)
_free = getattr(ctypes.CDLL(None), "malloc_trim", None)
_trimming = 0


def release_memory():
    """Soon gives memory that's no longer used back to the system; loading pictures and lists leaves a lot of it."""
    global _trimming

    def run():
        global _trimming
        _trimming = 0
        _free(0)
        return False
    if _free and not _trimming:
        _trimming = GLib.timeout_add_seconds(5, run)

MEMORY = {128: 250, 600: 4}  # pictures kept ready, by size
DISK = 20_000_000  # bytes of saved logos


class _Pictures:
    """The most recently shown logos; older ones are read from disk again when needed."""

    def __init__(self):
        self.sizes = {size: OrderedDict() for size in MEMORY}

    def __contains__(self, key):
        return key[0] in self.sizes[key[1]]

    def get(self, key):
        kept = self.sizes[key[1]]
        if key[0] in kept:
            kept.move_to_end(key[0])
        return kept.get(key[0])

    def put(self, key, loaded):
        kept = self.sizes[key[1]]
        kept[key[0]] = loaded
        while len(kept) > MEMORY[key[1]]:
            kept.popitem(last=False)


_textures = _Pictures()


def _logo_folder():
    return Path(GLib.get_user_cache_dir()) / "radio-world" / "logos"


def tidy_logos():
    """Deletes the saved logos that haven't been used for longest, when there are too many."""
    try:
        files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in _logo_folder().iterdir()), reverse=True, key=lambda x: x[0])
    except OSError:
        return
    total = 0
    for _, size, file in files:
        total += size
        if total > DISK:
            file.unlink(missing_ok=True)


def in_background(work, done):
    """Runs work() on a thread and done(result, error) back on the main one."""
    def run():
        try:
            result, error = work(), None
        except Exception as e:  # noqa: BLE001 - shown to the user as "couldn't load"
            result, error = None, e
        GLib.idle_add(lambda: done(result, error) and False)
    threading.Thread(target=run, daemon=True).start()


def _shrink(pixbuf, size):
    w, h = pixbuf.get_width(), pixbuf.get_height()
    if max(w, h) <= size:
        return pixbuf
    return pixbuf.scale_simple(max(w * size // max(w, h), 1), max(h * size // max(w, h), 1), GdkPixbuf.InterpType.BILINEAR)


def _load_logo(url, size):
    """(texture, average color as 0-1 numbers)"""
    if own := catalog.picture_path(url):
        data = own.read_bytes()
    else:
        path = _logo_folder() / hashlib.sha1(url.encode()).hexdigest()
        saved = path.exists()
        if saved:
            data = path.read_bytes()
            os.utime(path)
        else:
            data = net.get(url, 10, 3_000_000)
    if data[:4] == b"\x89PNG" or data[:3] == b"\xff\xd8\xff":  # nearly all of them; GTK reads these by itself
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
        loader = Gdk.TextureDownloader.new(texture)
        loader.set_format(Gdk.MemoryFormat.R8G8B8A8)
        pixels, stride = loader.download_bytes()
        pixbuf = GdkPixbuf.Pixbuf.new_from_bytes(pixels, GdkPixbuf.Colorspace.RGB, True, 8, texture.get_width(), texture.get_height(), stride)
    else:
        pixbuf = GdkPixbuf.Pixbuf.new_from_stream(Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(data)), None)
    if not own and not saved:
        if len(data) > 40_000:  # save a smaller copy, if it is smaller
            small = Gdk.Texture.new_for_pixbuf(_shrink(pixbuf, 360)).save_to_png_bytes().get_data()
            data = min(data, small, key=len)
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.name}.{threading.get_ident()}")
        part.write_bytes(data)
        os.replace(part, path)
    pixbuf = _shrink(pixbuf, size)
    dot = pixbuf.scale_simple(1, 1, GdkPixbuf.InterpType.BILINEAR).get_pixels()
    return Gdk.Texture.new_for_pixbuf(pixbuf), tuple(x / 255 for x in dot[:3])


class Logo(Gtk.Overlay):
    """A station's logo, or its initials until there is one."""

    def __init__(self, size, on_color=None):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER, overflow=Gtk.Overflow.HIDDEN)
        self.add_css_class("logo")
        self.size, self.on_color = size, on_color
        self._initials = Gtk.Label()
        self._image = Gtk.Image()
        self.set_child(self._initials)
        self.add_overlay(self._image)
        self._url, self._asked = None, False
        self.resize(size)

    def resize(self, size):
        self.size = size
        self.set_size_request(size, size)
        self._initials.set_attributes(Pango.AttrList.from_string(f"0 -1 size {int(size * 0.3 * Pango.SCALE)}"))
        self._fit(self._image.get_paintable())

    def _fit(self, texture):
        # A tiny logo isn't blown up to fill a big space.
        self._image.set_pixel_size(min(self.size, int(max(texture.get_width(), texture.get_height()) * 2.5)) if texture else self.size)

    def _put(self, loaded):
        texture, color = loaded or (None, None)
        self._image.set_from_paintable(texture)
        self._fit(texture)
        self._image.set_visible(bool(texture))
        self._initials.set_opacity(0 if texture else 1)
        if self.on_color:
            self.on_color(color)

    def set_logo(self, name, url, fetch=True):
        """With fetch=False, a logo that isn't ready waits for load()."""
        self._initials.set_text("".join(w[0] for w in name.split() if w[0].isalnum())[:2].upper())
        key = (url, 128 if self.size <= 64 else 600)
        if key == self._url and self._image.get_visible():
            return
        self._url, self._asked = key, False
        self._put(_textures.get(key))
        if fetch:
            self.load()

    def load(self):
        key = self._url
        if key and not self._asked and key not in _textures and key[0].startswith(("http", "app:")):
            self._asked = True

            def work():
                if self._url != key:
                    return  # scrolled past before its turn came
                try:
                    loaded = _load_logo(*key)
                except Exception:  # noqa: BLE001 - dead link or a broken picture: the initials stay
                    loaded = None
                GLib.idle_add(arrived, loaded)

            def arrived(loaded):
                _textures.put(key, loaded)
                release_memory()
                if loaded and self._url == key:
                    self._put(loaded)
                return False
            _pool.submit(work)


class Entry(GObject.Object):
    def __init__(self, data):
        super().__init__()
        self.data = data


class Row(Gtk.Box):
    """A station or podcast in the list."""

    def __init__(self, owner):
        super().__init__(spacing=12, css_classes=["station-row"])
        self.data, self.owner = None, owner
        self.logo = Logo(44)
        self.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["row-name"])
        self.sub = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["caption", "dim-label"])
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER, hexpand=True)
        text.append(self.name)
        text.append(self.sub)
        self.append(self.logo)
        self.append(text)
        for icon, label, action in owner.buttons:
            b = Gtk.Button(icon_name=icon, valign=Gtk.Align.CENTER, tooltip_text=t(label), css_classes=["flat", "circular"])
            b.connect("clicked", lambda _b, act=action: act(self.data))
            self.append(b)

    def bind(self, data):
        self.data = data
        self.name.set_text(data["name"])
        self.set_tooltip_text(data["name"])
        sub = data.get("author", "") if data["kind"] == "podcast" else catalog.subtitle(data)
        self.sub.set_text(sub)
        self.sub.set_visible(bool(sub))
        self.logo.set_logo(data["name"], data["logo"], fetch=False)
        self.refresh()

    def refresh(self):
        player = self.owner.player
        now = player.item and player.status != "stopped" and player.item.get("uuid", 0) == self.data.get("uuid", 1)
        (self.add_css_class if now else self.remove_css_class)("current")


class StationList(Gtk.Stack):
    """The list, with its loading, empty and error screens. buttons: [(icon, text key, action(item))] on every row."""

    def __init__(self, player, on_open, on_retry=None, buttons=(), on_end=None):
        super().__init__(vexpand=True)
        self.player, self.buttons = player, buttons
        self.model = Gio.ListStore(item_type=Entry)
        self.rows = set()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", lambda _f, li: li.set_child(Row(self)))
        factory.connect("bind", self._bind)
        factory.connect("unbind", lambda _f, li: self.rows.discard(li.get_child()))
        self.view = Gtk.ListView(model=Gtk.NoSelection(model=self.model), factory=factory, single_click_activate=True,
                                 css_classes=["navigation-sidebar"])
        self.view.connect("activate", lambda _v, i: on_open(self.model[i].data))
        self.scroller = Gtk.ScrolledWindow(child=self.view, hscrollbar_policy=Gtk.PolicyType.NEVER)
        if on_end:
            near = lambda a: a.get_value() > 0 and a.get_value() + a.get_page_size() > a.get_upper() - 1200 and on_end()
            self.scroller.get_vadjustment().connect("value-changed", near)
        self.empty = Adw.StatusPage(icon_name="audio-x-generic-symbolic", title=t("nothing_found"), css_classes=["compact"])
        self.failed = Adw.StatusPage(icon_name="network-offline-symbolic", title=t("load_failed"), css_classes=["compact"])
        if on_retry:
            retry = Gtk.Button(label=t("retry"), halign=Gtk.Align.CENTER, css_classes=["pill", "suggested-action"])
            retry.connect("clicked", lambda _b: on_retry())
            self.failed.set_child(retry)
        spinner = Adw.Spinner(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, width_request=40, height_request=40)
        for name, child in (("list", self.scroller), ("empty", self.empty), ("failed", self.failed), ("loading", spinner)):
            self.add_named(child, name)
        player.connect("changed", lambda _p: self.refresh())
        # GTK prepares about 200 rows at a time; logos are fetched only for those near the visible part.
        self._look = 0
        adjustment = self.scroller.get_vadjustment()
        adjustment.connect("value-changed", lambda _a: self._look_soon())
        adjustment.connect("changed", lambda _a: self._look_soon())
        self.connect("map", lambda _w: self._look_soon())

    def _bind(self, _factory, item):
        row = item.get_child()
        row.bind(item.get_item().data)
        row.position = item.get_position()
        self.rows.add(row)
        self._look_soon()

    def _look_soon(self):
        if not self._look:
            self._look = GLib.timeout_add(120, self._fetch_logos)

    def _fetch_logos(self):
        self._look = 0
        a, count = self.scroller.get_vadjustment(), len(self.model)
        if count and a.get_upper() > 0 and self.get_mapped():
            per_row = a.get_upper() / count
            first, last = a.get_value() / per_row - 6, (a.get_value() + a.get_page_size()) / per_row + 6
            for row in sorted(self.rows, key=lambda r: r.position):
                if first <= row.position <= last:
                    row.logo.load()
        return False

    def refresh(self):
        for row in self.rows:
            row.refresh()

    @property
    def items(self):
        return [e.data for e in self.model]

    def extend(self, items):
        self.model.splice(len(self.model), 0, [Entry(i) for i in items])

    def fill(self, items, stay=False):
        """Shows another list, from its top; [stay]: it's the same list with a small change."""
        if not stay and len(self.model):
            # GTK holds on to the place it was scrolled to, also in a list with other contents. Emptied, it has none.
            self.model.remove_all()
            self.scroller.get_vadjustment().set_value(0)
        self.model.splice(0, len(self.model), [Entry(i) for i in items])
        self.set_visible_child_name("list" if items else "empty")
        if items and not stay:
            self.view.scroll_to(0, Gtk.ListScrollFlags.NONE, None)


def open_dialog(dialog, window):
    """Shows one of the app's own windows, which also closes with a click outside it."""
    def outside(x, y):
        # The dialog itself covers the whole main window; its content is only the visible part.
        found, area = dialog.get_child().compute_bounds(dialog)
        return found and not (area.get_x() <= x <= area.get_x() + area.get_width() and area.get_y() <= y <= area.get_y() + area.get_height())
    pressed = []
    click = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    click.connect("pressed", lambda _g, _n, x, y: pressed.append(outside(x, y)))
    click.connect("released", lambda _g, _n, x, y: dialog.close() if pressed and pressed.pop() and outside(x, y) else None)
    dialog.add_controller(click)
    dialog.present(window)


class Chooser(Adw.Dialog):
    """Pick one from a long list, with search. rows: [(value, label, detail)]"""

    def __init__(self, title, rows, on_pick):
        super().__init__(title=title, content_width=420, content_height=560)
        self.box = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE, valign=Gtk.Align.START,
                               margin_start=12, margin_end=12, margin_bottom=12)
        search = Gtk.SearchEntry(hexpand=True, margin_start=12, margin_end=12, margin_bottom=8, placeholder_text=t("search"))
        for value, label, detail in rows:
            row = Adw.ActionRow(title=GLib.markup_escape_text(label), subtitle=detail, activatable=True)
            row.value, row.words = value, f"{label} {value}".lower()
            self.box.append(row)
        self.box.set_filter_func(lambda row: search.get_text().lower().strip() in row.words)
        search.connect("search-changed", lambda _s: self.box.invalidate_filter())

        def pick(_box, row):
            self.close()
            on_pick(row.value)
        self.box.connect("row-activated", pick)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=self.box, vexpand=True))
        view.add_top_bar(Adw.HeaderBar())
        view.add_top_bar(search)
        self.set_child(view)
        self.set_focus(search)
