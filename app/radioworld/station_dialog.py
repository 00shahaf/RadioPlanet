"""Adding and editing the user's own stations."""
from gi.repository import Adw, GLib, Gtk

from . import custom
from .i18n import t
from .widgets import in_background


class StationDialog(Adw.Dialog):
    def __init__(self, player, on_saved, station=None):
        super().__init__(title=t("edit_station") if station else t("add_station"), content_width=460)
        self.player, self.on_saved, self.station = player, on_saved, station
        self.stream = station["url"] if station else None  # the checked stream behind the link
        self.turn = 0
        self.was_playing = None

        self.link = Adw.EntryRow(title=t("add_link"), input_purpose=Gtk.InputPurpose.URL)
        self.name = Adw.EntryRow(title=t("add_name"))
        self.logo = Adw.EntryRow(title=t("add_logo"), input_purpose=Gtk.InputPurpose.URL)
        if station:
            for row, key in ((self.link, "url"), (self.name, "name"), (self.logo, "logo")):
                row.set_text(station[key])
        group = Adw.PreferencesGroup(description=t("add_link_help"))
        for row in (self.link, self.name, self.logo):
            group.add(row)
        self.spinner = Adw.Spinner(visible=False)
        self.result = Gtk.Label(wrap=True, xalign=0, hexpand=True)
        status = Gtk.Box(spacing=8)
        status.append(self.spinner)
        status.append(self.result)
        self.check = Gtk.Button(label=t("add_find"), css_classes=["pill"])
        self.listen = Gtk.Button(label=t("a11y_listen"), css_classes=["pill"], sensitive=bool(station))
        self.save = Gtk.Button(label=t("rec_save"), css_classes=["suggested-action"], sensitive=False)
        buttons = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        buttons.append(self.check)
        buttons.append(self.listen)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16, margin_start=16, margin_end=16, margin_top=8, margin_bottom=20)
        for w in (group, status, buttons):
            body.append(w)
        header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        cancel = Gtk.Button(label=t("rec_cancel"))
        cancel.connect("clicked", lambda _b: self.close())
        header.pack_start(cancel)
        header.pack_end(self.save)
        view = Adw.ToolbarView(content=body)
        view.add_top_bar(header)
        self.set_child(view)
        self.set_focus(self.link)

        self.link.connect("changed", self._link_changed)
        self.link.connect("entry-activated", lambda _r: self._check())
        self.name.connect("changed", lambda _r: self._refresh())
        self.logo.connect("changed", lambda _r: self._refresh())
        self.check.connect("clicked", lambda _b: self._check())
        self.listen.connect("clicked", lambda _b: self.player.play(self._made(), []))
        self.save.connect("clicked", lambda _b: self._save())

    def _address(self):
        text = self.link.get_text().strip()
        return text if "://" in text or not text else "http://" + text

    def _valid(self):
        return self._address().lower().startswith(("http://", "https://")) and "." in self._address() or "localhost" in self._address()

    def _made(self):
        url = self.stream or self._address()
        made = custom.station(self.name.get_text().strip() or custom.name_from(url), url, self.logo.get_text().strip())
        if self.station:
            made = {**self.station, "name": made["name"], "url": made["url"], "logo": made["logo"]}
        return made

    def _link_changed(self, _row):
        self.turn += 1
        self.stream = None
        self.spinner.set_visible(False)
        self.result.set_text("")
        self._refresh()

    def _refresh(self):
        self.save.set_label(t("rec_save") if self.stream or not self.result.get_text() else t("add_anyway"))
        self.save.set_sensitive(self._valid() and not self.spinner.get_visible())
        self.listen.set_sensitive(bool(self.stream))
        self.check.set_sensitive(self._valid() and not self.spinner.get_visible())

    def _check(self, then=None):
        if not self._valid():
            self.result.set_text(t("add_bad_link"))
            return
        self.turn += 1
        turn, link = self.turn, self._address()
        self.spinner.set_visible(True)
        self.result.set_text(t("add_checking"))
        self._refresh()

        def done(found, error):
            if turn != self.turn:
                return
            self.spinner.set_visible(False)
            if error:
                print("check:", link, error)
                self.result.set_text(t("add_not_found"))
            else:
                self.stream, name, logo = found
                self.result.set_text(t("add_found"))
                if not self.name.get_text().strip():
                    self.name.set_text(name)
                if logo and not self.logo.get_text().strip():
                    self.logo.set_text(logo)
            self._refresh()
            if then and not error:
                then()
        in_background(lambda: custom.probe(link), done)

    def _save(self):
        # A link that hasn't been checked is checked first; "Save anyway" skips that.
        if not self.stream and not self.result.get_text():
            return self._check(then=self._save)
        made = self._made()
        if any(s["url"] == made["url"] and s["uuid"] != made["uuid"] for s in self.player.store.custom):
            self.result.set_text(t("add_have"))
            return
        self.player.store.save_custom(made)
        self.close()
        self.on_saved(made)
