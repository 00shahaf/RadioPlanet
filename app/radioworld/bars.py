"""The bars that follow the music."""
from functools import lru_cache

from gi.repository import Gdk, GLib, Graphene, Gsk, Gtk

COUNT = 32
LOW, HIGH = 50, 12000  # the pitches shown, in Hz: bass on the left
QUIET, LOUD = -62, -16  # in dB, at the left end
WIDTH, GAP, DOT = 6, 4, 3  # in pixels


@lru_cache(2)
def _places(size, rate):
    """For each bar: the measurements it covers, how far it lies between two of them, and its boost."""
    step, out = rate / 2 / size, []
    for i in range(COUNT):
        a, b = (LOW * (HIGH / LOW) ** (x / COUNT) / step for x in (i, i + 1))
        boost = 14 * i / COUNT - QUIET  # music is always quieter toward the high end
        if b - a < 1:  # narrower than one measurement: between two of them
            at = max((a + b) / 2 - 0.5, 0)
            n = min(int(at), size - 2)
            out.append((n, n + 2, at - n, boost))
        else:
            out.append((min(int(a), size - 1), int(b), None, boost))
    return out


def heights(magnitudes, rate):
    """Loudness per pitch, as GStreamer measures it, to COUNT numbers from 0 to 1. Each bar covers the same musical range."""
    out = []
    for a, b, part, boost in _places(len(magnitudes), rate):
        db = max(magnitudes[a:b]) if part is None else magnitudes[a] * (1 - part) + magnitudes[a + 1] * part
        out.append(min(max((db + boost) / (LOUD - QUIET), 0), 1))
    return out


class Bars(Gtk.Widget):
    def __init__(self, player):
        super().__init__(css_classes=["bars"], halign=Gtk.Align.CENTER, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.set_size_request(COUNT * (WIDTH + GAP) - GAP, 56)
        self.player, self.levels, self._window, self._falling = player, [0.0] * COUNT, None, 0
        player.connect("spectrum", lambda _p, magnitudes, rate: self._show(heights(magnitudes, rate)))
        self.readable = True
        player.connect("unmeasured", lambda _p: self._unreadable())
        player.connect("changed", lambda _p: self.refresh())
        self.connect("map", lambda _w: self._mapped())
        self.connect("unmap", lambda _w: self.refresh())

    def _mapped(self):
        if not self._window:
            self._window = self.get_root()
            self._window.connect("notify::suspended", lambda *_: self.refresh())  # minimized or fully covered
        self.refresh()

    def _unreadable(self):
        self.readable = False
        self.refresh()

    def refresh(self):
        """Measures the sound only while the bars can be seen."""
        self.set_visible(self.readable and self.player.store.get("bars", True))
        self.player.measure(self.get_mapped() and not self._window.is_suspended())
        if self.player.status != "playing" and not self._falling and any(self.levels):
            self._falling = GLib.timeout_add(42, self._fall)

    def _fall(self):
        if self.player.status != "playing" and any(self.levels) and self.get_mapped():
            self._show([0.0] * COUNT)
            return True
        self._falling = 0
        return False

    def _show(self, new):
        # Up at once, down gently.
        self.levels = [max(n, old - 0.08, 0.0) if n < old else old + (n - old) * 0.7 for n, old in zip(new, self.levels)]
        self.queue_draw()

    def do_snapshot(self, snapshot):
        height, color = self.get_height(), self.get_color()
        faint = Gdk.RGBA(color.red, color.green, color.blue, color.alpha * 0.35)
        shape = Gsk.RoundedRect()
        for i, level in enumerate(self.levels):
            h = DOT + level * (height - DOT)
            area = Graphene.Rect().init(i * (WIDTH + GAP), height - h, WIDTH, h)
            shape.init_from_rect(area, min(WIDTH, h) / 2)
            snapshot.push_rounded_clip(shape)
            snapshot.append_color(color if level > 0.02 else faint, area)
            snapshot.pop()
