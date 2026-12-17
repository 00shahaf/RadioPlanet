"""MPRIS: media keys and the system's media controls."""
from gi.repository import Gio, GLib

from . import APP_ID, catalog

def _picture(logo):
    """Where programs outside the sandbox find a picture that comes with the app."""
    own = catalog.picture_path(logo)
    if not own:
        return logo
    info = GLib.KeyFile()
    try:
        info.load_from_file("/.flatpak-info", GLib.KeyFileFlags.NONE)
        own = str(own).replace("/app", info.get_string("Instance", "app-path"), 1)
    except GLib.Error:
        pass  # not in a Flatpak
    return GLib.filename_to_uri(str(own), None)


PATH = "/" + APP_ID.replace(".", "/")
MPRIS = "org.mpris.MediaPlayer2"

MPRIS_XML = f"""<node>
<interface name="{MPRIS}">
  <method name="Raise"/><method name="Quit"/>
  <property name="CanQuit" type="b" access="read"/><property name="CanRaise" type="b" access="read"/>
  <property name="HasTrackList" type="b" access="read"/><property name="Identity" type="s" access="read"/>
  <property name="DesktopEntry" type="s" access="read"/>
  <property name="SupportedUriSchemes" type="as" access="read"/><property name="SupportedMimeTypes" type="as" access="read"/>
</interface>
<interface name="{MPRIS}.Player">
  <method name="Next"/><method name="Previous"/><method name="Pause"/><method name="PlayPause"/><method name="Stop"/><method name="Play"/>
  <method name="Seek"><arg type="x" direction="in"/></method>
  <method name="SetPosition"><arg type="o" direction="in"/><arg type="x" direction="in"/></method>
  <method name="OpenUri"><arg type="s" direction="in"/></method>
  <signal name="Seeked"><arg type="x"/></signal>
  <property name="PlaybackStatus" type="s" access="read"/><property name="Rate" type="d" access="read"/>
  <property name="MinimumRate" type="d" access="read"/><property name="MaximumRate" type="d" access="read"/>
  <property name="Metadata" type="a{{sv}}" access="read"/><property name="Volume" type="d" access="readwrite"/>
  <property name="Position" type="x" access="read"/>
  <property name="CanGoNext" type="b" access="read"/><property name="CanGoPrevious" type="b" access="read"/>
  <property name="CanPlay" type="b" access="read"/><property name="CanPause" type="b" access="read"/>
  <property name="CanSeek" type="b" access="read"/><property name="CanControl" type="b" access="read"/>
</interface></node>"""


class Mpris:
    def __init__(self, app, bus):
        self.app, self.player, self.bus = app, app.player, bus
        self.mpris_on = False
        for iface in Gio.DBusNodeInfo.new_for_xml(MPRIS_XML).interfaces:
            self.bus.register_object("/org/mpris/MediaPlayer2", iface, self._mpris_call, self._mpris_get, self._mpris_set)
        self.player.connect("changed", lambda _p: self._changed())

    def _changed(self):
        if not self.mpris_on and self.player.item:
            self.mpris_on = True
            Gio.bus_own_name_on_connection(self.bus, f"{MPRIS}.{APP_ID}", Gio.BusNameOwnerFlags.NONE, None, None)
        values = {k: self._mpris_get(None, None, None, f"{MPRIS}.Player", k)
                  for k in ("PlaybackStatus", "Metadata", "CanGoNext", "CanGoPrevious", "CanSeek", "CanPlay", "Volume")}
        self.bus.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             GLib.Variant("(sa{sv}as)", (f"{MPRIS}.Player", values, [])))

    def _mpris_call(self, _bus, _sender, _path, _iface, method, args, call):
        p, args = self.player, args.unpack()
        if method == "Raise":
            self.app.show_window()
        elif method == "Quit":
            GLib.idle_add(self.app.quit_all)
        elif method == "PlayPause":
            p.toggle()
        elif method == "Play" and p.status not in ("playing", "connecting"):
            p.toggle()
        elif method == "Pause" and p.status in ("playing", "connecting"):
            p.pause()
        elif method == "Stop":
            p.stop()
        elif method in ("Next", "Previous"):
            p.skip(1 if method == "Next" else -1)
        elif method in ("Seek", "SetPosition") and p.duration:
            at = p.position + args[0] / 1e6 if method == "Seek" else args[1] / 1e6
            p.seek_to(at)
            self.bus.emit_signal(None, "/org/mpris/MediaPlayer2", f"{MPRIS}.Player", "Seeked", GLib.Variant("(x)", (int(at * 1e6),)))
        call.return_value(None)

    def _mpris_get(self, _bus, _sender, _path, _iface, name):
        p = self.player
        if name == "Metadata":
            item = p.item
            if not item:
                return GLib.Variant("a{sv}", {"mpris:trackid": GLib.Variant("o", PATH + "/none")})
            artist = item["name"] if p.live else item["podcast"]
            data = {"mpris:trackid": GLib.Variant("o", PATH + "/current"),
                    "xesam:title": GLib.Variant("s", p.title or item["name"]),
                    "xesam:artist": GLib.Variant("as", [artist if p.title or not p.live else "Radio Planet"])}
            if item["logo"].startswith(("http", "app:")):
                data["mpris:artUrl"] = GLib.Variant("s", _picture(item["logo"]))
            if p.duration:
                data["mpris:length"] = GLib.Variant("x", int(p.duration * 1e6))
            return GLib.Variant("a{sv}", data)
        status = {"playing": "Playing", "connecting": "Playing", "paused": "Paused"}.get(p.status, "Stopped")
        kind, value = {
            "CanQuit": ("b", True), "CanRaise": ("b", True), "HasTrackList": ("b", False), "Identity": ("s", "Radio Planet"),
            "DesktopEntry": ("s", APP_ID), "SupportedUriSchemes": ("as", []), "SupportedMimeTypes": ("as", []),
            "PlaybackStatus": ("s", status), "Rate": ("d", 1.0), "MinimumRate": ("d", 1.0), "MaximumRate": ("d", 1.0),
            "Volume": ("d", p.volume), "Position": ("x", int(p.position * 1e6)), "CanGoNext": ("b", len(p.queue) > 1),
            "CanGoPrevious": ("b", len(p.queue) > 1), "CanPlay": ("b", bool(p.item)), "CanPause": ("b", True),
            "CanSeek": ("b", p.duration > 0), "CanControl": ("b", True)}[name]
        return GLib.Variant(kind, value)

    def _mpris_set(self, _bus, _sender, _path, _iface, name, value):
        if name == "Volume":
            self.player.set_volume(value.unpack())
        return True
