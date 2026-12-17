"""Radio Planet for Linux."""
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gio, GLib, Gst, Gtk  # noqa: E402

from . import APP_ID, CONTACT, DONATE_URL, VERSION, WEBSITE, theme  # noqa: E402
from .i18n import t  # noqa: E402
from .player import Player  # noqa: E402
from .mpris import Mpris  # noqa: E402
from .store import Store  # noqa: E402


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)
        self.donate_url = DONATE_URL
        self.window = None
        self.store = Store()
        self.player = Player(self.store)
        self.mpris = None

    def do_dbus_register(self, bus, path):
        self.mpris = Mpris(self, bus)
        return Adw.Application.do_dbus_register(self, bus, path)

    def do_startup(self):
        Adw.Application.do_startup(self)
        for name, action, keys in (("preferences", self._preferences, ["<Control>comma"]), ("about", self._about, []),
                                   ("donate", lambda: self._open(DONATE_URL), []), ("quit", self.quit_all, ["<Control>q"]),
                                   ("search", lambda: self.window and self.window.focus_search(), ["<Control>f"])):
            a = Gio.SimpleAction.new(name, None)
            a.connect("activate", lambda _a, _v, act=action: act())
            self.add_action(a)
            self.set_accels_for_action(f"app.{name}", keys)
        sleep = Gio.SimpleAction.new("sleep", GLib.VariantType.new("i"))
        sleep.connect("activate", lambda _a, v: self.player.set_sleep(v.unpack()))
        self.add_action(sleep)

    def do_activate(self):
        self.show_window()

    def show_window(self):
        if not self.window:
            from .widgets import tidy_logos
            from .window import Window
            self.window = Window(self)
            threading.Thread(target=tidy_logos, daemon=True).start()
        self.window.present()

    def quit_all(self):
        """Closing the window ends the app, also while something plays."""
        self.player.stop()
        if self.window:
            self.window.remember_size()
        self.quit()

    def _open(self, url):
        Gtk.UriLauncher(uri=url).launch(self.window, None, None)

    def _preferences(self):
        from .widgets import open_dialog
        if not self.window:
            return
        names = theme.NAMES
        dialog = Adw.PreferencesDialog()
        page, group = Adw.PreferencesPage(), Adw.PreferencesGroup()
        themes = Adw.ComboRow(title=t("theme"), model=Gtk.StringList.new(
            [t("theme_auto"), t("theme_dark"), t("theme_light"), t("theme_patriot"), t("theme_beach"), t("theme_night"), t("theme_lavender"),
             t("theme_forest"), t("theme_cloud"), t("theme_sand"), t("theme_rose"), t("theme_mint")]))
        themes.set_selected(names.index(self.store.get("theme", "auto")) if self.store.get("theme", "auto") in names else 0)

        def picked(row, _p):
            self.store.set("theme", names[row.get_selected()])
            self.window.retheme()
        themes.connect("notify::selected", picked)
        bars = Adw.SwitchRow(title=t("bars"), active=self.store.get("bars", True))

        def switched(row, _p):
            self.store.set("bars", row.get_active())
            self.window.now.bars.refresh()
        bars.connect("notify::active", switched)
        group.add(themes)
        group.add(bars)
        page.add(group)
        dialog.add(page)
        open_dialog(dialog, self.window)

    def _about(self):
        from .widgets import open_dialog
        about = Adw.AboutDialog(application_name="Radio Planet", application_icon=APP_ID, version=VERSION, website=WEBSITE,
                                support_url=f"mailto:{CONTACT}", issue_url=f"{WEBSITE}/issues", developer_name="Dumpster Fire Studio",
                                copyright="© 2026 Dumpster Fire Studio", license_type=Gtk.License.GPL_3_0_ONLY,
                                comments=t("data_credit"))
        if DONATE_URL:
            about.add_link(t("donate"), DONATE_URL)
        open_dialog(about, self.window)


def main():
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Radio Planet")
    Gst.init(None)
    return App().run(sys.argv)
