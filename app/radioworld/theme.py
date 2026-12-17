"""The app's color themes as libadwaita colors: Dark, Light, Beach, the widget's soft sets, and Patriot (the country's flag, with the same
legibility rules as the Android app)."""
from gi.repository import Adw, Gdk, Gtk

from . import catalog

# background, surface, raised surface, accent, main color, text on it, text
DARK = ("0E1424", "182036", "222C47", "FFC93C", "2F6BEA", "FFFFFF", "F2F4FA")
LIGHT = ("F7F8FB", "E8ECF4", "D9DFEB", "2563EB", "2563EB", "FFFFFF", "141A2A")
BEACH = ("F3E6CC", "EAD8B5", "E0CB9F", "2F86BC", "8ECDEE", "16384D", "3B2A18")
# background, text, main color: the same sets as the widget's (Looks.qml)
SOFT = {"night": ("252B3B", "ECEFF8", "9DB8F5"), "lavender": ("322D47", "F0EDFA", "BFAEF2"), "forest": ("24332F", "E8F2ED", "8FCBB0"),
        "cloud": ("F4F6FB", "2F3648", "6F90E6"), "sand": ("F5ECDC", "4A3C2A", "D09A5B"), "rose": ("F8EAED", "4C343B", "D58A9D"),
        "mint": ("E7F3ED", "28433B", "62AC92")}
NAMES = ["auto", "dark", "light", "patriot", "beach", *SOFT]
WHITE, BLACK = (0xF7 / 255,) * 3, (0x14 / 255,) * 3

_rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
_hex = lambda c: "#" + "".join(f"{round(x * 255):02x}" for x in c)
_mix = lambda a, b, f: tuple(x + (y - x) * f for x, y in zip(a, b))


def _luminance(c):
    r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    a, b = sorted((_luminance(a) + 0.05, _luminance(b) + 0.05))
    return b / a


def _text_on(c):
    return WHITE if _contrast(WHITE, c) >= _contrast(BLACK, c) else BLACK


def _stand_out(c, behind):
    if _contrast(c, behind) >= 1.6 or sum((x - y) ** 2 for x, y in zip(c, behind)) ** 0.5 >= 0.45:
        return c
    toward = (1.0,) * 3 if _luminance(behind) < 0.3 else (0.0,) * 3
    for step in range(1, 7):
        shaded = _mix(c, toward, step * 0.12)
        if _contrast(shaded, behind) >= 1.6:
            break
    return shaded


def _patriot(country):
    flag = catalog.COUNTRIES.get(country, {}).get("flag")
    if not flag:
        return None
    bg, primary, _second, highlight = map(_rgb, flag)
    text = _text_on(bg)
    surface = _mix(bg, text, 0.10)
    primary = _stand_out(primary, surface)
    if _contrast(highlight, surface) < 2:
        highlight = text
    return bg, surface, _mix(bg, text, 0.18), highlight, primary, _text_on(primary), text


def _soft(name):
    bg, text, primary = map(_rgb, SOFT[name])
    surface, accent = _mix(bg, text, 0.06), primary
    while _contrast(accent, surface) < 3.5:  # it's used for text too
        accent = _mix(accent, text, 0.1)
    return bg, surface, _mix(bg, text, 0.14), accent, primary, _text_on(primary), text


_provider = Gtk.CssProvider()
_base = Gtk.CssProvider()
_base.load_from_string("""
.station-row { padding: 5px 2px; }
.station-row .row-name { font-weight: 600; }
.station-row.current .row-name { color: var(--ring-color); }
listview.navigation-sidebar { background: transparent; }
scrollbar.vertical slider { min-height: 64px; }  /* the same size however long the list gets */
.logo { border-radius: 18%; background: #ffffff; color: #39435c; font-weight: 800; }
.hero .logo { box-shadow: 0 10px 34px alpha(black, 0.28); }
.hero .song { font-size: 1.7em; font-weight: 800; }
.hero .artist { font-size: 1.2em; }
.hero .station { font-size: 1.15em; font-weight: 700; }
.bars { color: var(--ring-color); }
.play-button { min-width: 64px; min-height: 64px; }
.play-button image { -gtk-icon-size: 28px; }
.mini-bar { background: var(--bar-bg-color); color: var(--bar-fg-color); padding: 8px 12px; }
.filter { font-weight: 600; }
.support { padding: 8px 22px; }
.red-heart { color: #f0394d; }
.live-dot { color: #ff4d5e; font-weight: 800; font-size: 0.85em; }
""")


def apply(name, country):
    """[name]: one of NAMES; auto is dark or light, as the system."""
    display = Gdk.Display.get_default()
    manager = Adw.StyleManager.get_default()
    colors = _patriot(country) if name == "patriot" else _soft(name) if name in SOFT else None
    if name == "auto":
        manager.set_color_scheme(Adw.ColorScheme.DEFAULT)
        name = "dark" if manager.get_dark() else "light"
        fixed = False
    else:
        fixed = True
    if colors is None:
        colors = tuple(map(_rgb, {"light": LIGHT, "beach": BEACH}.get(name, DARK)))
    bg, surface, raised, accent, primary, on_primary, text = colors
    if fixed:
        dark = _luminance(bg) < _luminance(text)
        manager.set_color_scheme(Adw.ColorScheme.FORCE_DARK if dark else Adw.ColorScheme.FORCE_LIGHT)
    v = {"window-bg-color": bg, "window-fg-color": text, "view-bg-color": bg, "view-fg-color": text,
         "headerbar-bg-color": bg, "headerbar-fg-color": text, "headerbar-backdrop-color": bg,
         "sidebar-bg-color": surface, "sidebar-fg-color": text, "sidebar-backdrop-color": surface, "sidebar-border-color": raised,
         "card-bg-color": surface, "card-fg-color": text, "popover-bg-color": raised, "popover-fg-color": text,
         "dialog-bg-color": surface, "dialog-fg-color": text, "accent-bg-color": primary, "accent-fg-color": on_primary,
         "accent-color": accent, "ring-color": accent, "bar-bg-color": raised, "bar-fg-color": text}
    _provider.load_from_string(":root {" + "".join(f"--{k}: {_hex(c)};" for k, c in v.items()) + "}")
    for p in (_base, _provider):
        Gtk.StyleContext.add_provider_for_display(display, p, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)


_tint = Gtk.CssProvider()


def tint(color):
    """A faint glow of the logo's color behind the now-playing side."""
    glow = f"linear-gradient(to bottom, alpha({_hex(color)}, 0.30), transparent 75%)" if color else "none"
    _tint.load_from_string(f".hero {{ background-image: {glow}; }}")
    Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), _tint, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2)
