"""Playback of live stations and podcast episodes."""
import html
import os
import re
import threading
import time

from gi.repository import GLib, GObject, Gst

from . import USER_AGENT, catalog, net
from .i18n import t

SINK = os.environ.get("RADIOWORLD_SINK", "autoaudiosink")


def split_song(text, station=""):
    """("song", "artist") from what a station sends, usually "Artist - Song". Either can be empty."""
    text = html.unescape(text).strip(" -–|\t\r\n")
    inner = re.search(r'\btext="([^"]+)"', text)  # some networks wrap the song in ad-system details
    if inner:
        artist = text.partition("text=")[0].strip(" -–")
        return inner[1].strip(), artist
    if not text or re.match(r"https?://|\w+=", text) or text.lower() == station.lower():
        return "", ""
    artist, dash, song = re.sub(r"\s[–—]\s", " - ", text).partition(" - ")
    return (song.strip(), artist.strip()) if dash else (text, "")


class Player(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),  # what's playing, its status, favorites
        "tick": (GObject.SignalFlags.RUN_FIRST, None, ()),  # twice a second while something plays
        "spectrum": (GObject.SignalFlags.RUN_FIRST, None, (object, int)),  # loudness per pitch in dB, sample rate
        "unmeasured": (GObject.SignalFlags.RUN_FIRST, None, ()),  # the sound can't be measured here
        "message": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.item = None  # the station or episode
        self.queue = []
        self.status = "stopped"  # stopped, connecting, playing, paused, error
        self.title = ""  # the song, when the station sends it
        self.volume = store.get("volume", 1.0)
        self.sleep_at = None
        self._pipe = self._meter = self._level = None
        self._measuring = False
        self._timer = self._retry = 0
        self._fails = 0
        self._since = 0.0  # when the current attempt began
        self._turn = 0  # grows with every start and stop, so late answers are ignored

    @property
    def live(self):
        return bool(self.item) and self.item["kind"] == "station"

    @property
    def song(self):
        """(song, artist)"""
        return split_song(self.title, self.item["name"]) if self.live else ("", "")

    # ---- commands

    def play(self, item, queue=None):
        self._drop_pipe()
        item = catalog.current(item)
        if queue is not None:
            self.queue = list(queue)
        self.item, self.title, self._fails = item, "", 0
        self.status = "connecting"
        if self.live:
            self.store.set("last", item)
        self._connect()
        self._run_timer()
        self.emit("changed")

    def toggle(self):
        if self.status in ("playing", "connecting"):
            self.pause()
        elif self.status == "paused" and self._pipe:
            self.status = "playing"
            self._pipe.set_state(Gst.State.PLAYING)
            self._run_timer()
            self.emit("changed")
        elif self.item or self.store.get("last"):
            self.play(self.item or self.store.get("last"))

    def pause(self):
        if self.live or self.status != "playing":
            self.stop()  # live radio: playing again rejoins the broadcast
        else:
            self.status = "paused"
            self._pipe.set_state(Gst.State.PAUSED)
            self.emit("changed")

    def stop(self):
        self._drop_pipe()
        self.status, self.title = "stopped", ""
        self.emit("changed")

    def skip(self, step):
        """Next or previous station (or episode) in the list this one was started from."""
        urls = [i.get("url") for i in self.queue]
        if self.item and self.item["url"] in urls and len(urls) > 1:
            self.play(self.queue[(urls.index(self.item["url"]) + step) % len(urls)])

    def seek_to(self, seconds):
        """In an episode."""
        if self._pipe and self.duration:
            seconds = min(max(seconds, 0), max(self.duration - 1, 0))
            self._pipe.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT, int(seconds * Gst.SECOND))
            GLib.timeout_add(150, lambda: self.emit("tick"))

    def set_volume(self, volume):
        self.volume = min(max(volume, 0.0), 1.0)
        self._apply_volume()
        self.store.set("volume", round(self.volume, 3))
        self.emit("tick")

    def toggle_favorite(self, item=None):
        item = item or self.item
        if item and item["kind"] in ("station", "podcast"):
            self.store.toggle_favorite(item)
            self.emit("changed")
            if item["kind"] == "podcast":
                self.remember_feed(item)

    def measure(self, on):
        """Whether to send "spectrum" signals."""
        self._measuring = on
        if self._meter:
            self._meter.set_property("post-messages", on)

    def remember_feed(self, podcast):
        """Keeps a favorite podcast's own address, so it works without Apple's directory."""
        def work():
            try:
                if not podcast.get("feed"):
                    catalog.find_feed(podcast)
            except (OSError, ValueError):
                return
            if podcast["feed"]:
                GLib.idle_add(lambda: self.store.keep_address(podcast, "feed", podcast["feed"]))
        if self.store.is_favorite(podcast):
            threading.Thread(target=work, daemon=True).start()

    def set_sleep(self, minutes):
        self.sleep_at = time.monotonic() + minutes * 60 if minutes else None
        self._run_timer()
        self.emit("changed")

    # ---- what's going on

    @property
    def position(self):
        ok, pos = self._pipe.query_position(Gst.Format.TIME) if self._pipe and not self.live else (False, 0)
        return pos / Gst.SECOND if ok else 0.0

    @property
    def duration(self):
        if not self._pipe or self.live:
            return 0.0
        ok, length = self._pipe.query_duration(Gst.Format.TIME)
        return length / Gst.SECOND if ok and length > 0 else 0.0

    # ---- inside

    def _drop_pipe(self):
        self._turn += 1
        if self._retry:
            GLib.source_remove(self._retry)
            self._retry = 0
        pipe, self._pipe = self._pipe, None
        level, self._meter, self._level = self._level, None, None
        if pipe:
            pipe.get_bus().remove_signal_watch()
            level.set_property("mute", True)
            # Closing can wait for the network, so not here.
            threading.Thread(target=pipe.set_state, args=(Gst.State.NULL,), daemon=True).start()

    def _connect(self):
        self._since = time.monotonic()
        self._run_timer()
        # Each new attempt uses the station's next address, when it has more than one.
        addresses = [self.item["url"], *self.item.get("backups", [])]
        turn, url = self._turn, addresses[self._fails % len(addresses)]

        def look_up():
            try:
                found = net.resolve(url)
            except (OSError, ValueError):
                found = url
            GLib.idle_add(lambda: self._open(found) if turn == self._turn else None)
        if self.live:
            threading.Thread(target=look_up, daemon=True).start()
        else:
            self._open(url)

    def _open(self, url):
        pipe = Gst.ElementFactory.make("playbin3", None)
        pipe.set_property("uri", url)
        pipe.set_property("flags", 0x2 | 0x10)  # audio only, with software volume
        pipe.set_property("audio-sink", Gst.parse_bin_from_description(SINK, True))
        # The app's volume works on the sound itself. playbin's own volume and mute must not be used: they change the app's
        # entry in the system's volume settings, which the system remembers, so the next station would start muted.
        sound = Gst.Bin.new(None)
        self._level = Gst.ElementFactory.make("volume", None)
        self._meter = Gst.ElementFactory.make("spectrum", None)
        parts = [Gst.ElementFactory.make("audioconvert", None), self._level]
        if self._meter:
            for name, value in (("bands", 256), ("interval", Gst.SECOND // 24), ("threshold", -80), ("post-messages", self._measuring)):
                self._meter.set_property(name, value)
            parts.insert(1, self._meter)
        else:
            self.emit("unmeasured")
        for part in parts:
            sound.add(part)
        for part, following in zip(parts, parts[1:]):
            part.link(following)
        sound.add_pad(Gst.GhostPad.new("sink", parts[0].get_static_pad("sink")))
        sound.add_pad(Gst.GhostPad.new("src", parts[-1].get_static_pad("src")))
        pipe.set_property("audio-filter", sound)
        if not self.store.get("own_volume"):  # once: undoes what earlier versions left in the system's settings
            pipe.set_property("mute", False)
            pipe.set_property("volume", 1.0)
        pipe.connect("source-setup", self._set_up_source)
        self._pipe = pipe
        self._apply_volume()
        bus = pipe.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_message, pipe)
        pipe.set_state(Gst.State.PLAYING)

    @staticmethod
    def _set_up_source(_pipe, source):
        if source.find_property("user-agent"):
            source.set_property("user-agent", USER_AGENT)
        if source.find_property("timeout"):
            source.set_property("timeout", 15)  # seconds without sound from the station, then it connects again

    def _apply_volume(self):
        if self._level:
            self._level.set_property("volume", self.volume ** 3)  # cubic: even steps to the ear

    def _on_message(self, _bus, msg, pipe):
        if pipe is not self._pipe:
            return
        if msg.type == Gst.MessageType.ERROR:
            print(f"{self.item['name']}: {msg.parse_error()[0].message}")
            self._failed()
        elif msg.type == Gst.MessageType.EOS:
            self._failed() if self.live else self.stop()
        elif msg.type == Gst.MessageType.BUFFERING:
            if self.status in ("playing", "connecting"):
                pipe.set_state(Gst.State.PLAYING if msg.parse_buffering() >= 100 else Gst.State.PAUSED)
        elif msg.type == Gst.MessageType.STATE_CHANGED and msg.src is pipe:
            if msg.parse_state_changed()[1] == Gst.State.PLAYING and self.status == "connecting":
                self.status = "playing"
                self.store.set("own_volume", True)
                self.emit("changed")
        elif msg.type == Gst.MessageType.ELEMENT and msg.src is self._meter:
            self._measured(msg.get_structure(), pipe)
        elif msg.type == Gst.MessageType.TAG and self.live:
            ok, title = msg.parse_tag().get_string(Gst.TAG_TITLE)
            if ok and title.strip() != self.title:
                self.title = title.strip()
                self.emit("changed")

    def _measured(self, found, pipe):
        """Sound is measured a little before it's heard, so this waits for that moment."""
        caps, clock = self._meter.get_static_pad("sink").get_current_caps(), pipe.get_clock()
        ok, when = found.get_clock_time("running-time")
        if not caps or not clock or not ok:
            return
        rate = caps.get_structure(0).get_int("rate")[1]
        # Python can't read GStreamer's lists directly, only their text. If its form ever changes, there are no bars.
        try:
            values = [float(x) for x in re.search(r"magnitude=\(float\)[{<]([^}>]*)", found.to_string())[1].split(",")]
        except (TypeError, ValueError):
            self.measure(False)
            self.emit("unmeasured")
            return

        def send():
            if pipe is self._pipe and self.status == "playing" and self._measuring:
                self.emit("spectrum", values, rate)
            return False
        wait = (when + pipe.get_base_time() - clock.get_time()) // Gst.MSECOND
        if wait < 2000:
            GLib.timeout_add(max(wait, 0), send)

    def _failed(self):
        """Tries a station again a few times, waiting longer each time."""
        if time.monotonic() - self._since > 60:
            self._fails = 0  # it had been playing fine
        self._drop_pipe()
        self._fails += 1
        if not self.live or self._fails > 3:
            self.status = "error"
            self.emit("message", t("play_failed"))
        else:
            self.status = "connecting"

            def again():
                self._retry = 0
                self._connect()
                return False
            self._retry = GLib.timeout_add_seconds(2 ** self._fails, again)
            if self._fails == 2:
                self._look_again(self.item)
        self.emit("changed")

    def _look_again(self, item):
        """A station that doesn't answer may have moved: looks up its address today, and keeps it."""
        def work():
            url = catalog.fresh_address(item["uuid"])
            if url and url != item["url"]:
                GLib.idle_add(moved, url)

        def moved(url):
            self.store.keep_address(item, "url", url)
            if self.item is item and self.status in ("connecting", "error"):
                self._drop_pipe()
                self.item = {**item, "url": url, "backups": []}
                self.queue = [self.item if i is item else i for i in self.queue]
                self._fails = 2
                self.status = "connecting"
                self._connect()
                self.emit("changed")
            return False
        threading.Thread(target=work, daemon=True).start()

    def _run_timer(self):
        if not self._timer:
            self._timer = GLib.timeout_add(500, self._on_timer)

    def _on_timer(self):
        now = time.monotonic()
        if self.sleep_at and now >= self.sleep_at:
            self.sleep_at = None
            self.stop()
        if self.status == "connecting" and self._pipe and now - self._since > 25:
            self._failed()
        self.emit("tick")
        # Live radio has nothing to count, so once it plays, only the shut-off timer needs this.
        if (self.status in ("stopped", "error", "paused") or (self.live and self.status == "playing")) and not self.sleep_at:
            self._timer = 0
            return False
        return True
