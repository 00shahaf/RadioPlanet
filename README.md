# Radio Planet

<img src="app/data/icons/hicolor/scalable/apps/io.github._00shahaf.RadioPlanet.svg" width="128" alt="">

Live radio from around the world, for the Linux desktop. No ads, no account.

![Radio Planet playing a station](screenshots/app-playing.png)

There are two separate programs. Use either one, or both:

- **The app** works on any Linux desktop, and also plays podcasts.
- **The widget** puts the radio on your KDE Plasma 6 desktop or panel.

## Features

- About 70,000 stations built in, from all over the world
- Search, favorites, and your own stations from a link
- Song titles, when the station sends them
- Bars that move with the sound
- Color themes for every taste

The app also has regions and genres, podcasts with top charts and search, a shut-off timer, media keys, and importing stations from a playlist file or a station's web page.

| | |
|---|---|
| ![A light color theme](screenshots/app-light.png) | ![Podcasts](screenshots/app-podcasts.png) |

![The widget in three of its color sets](screenshots/widget.png)

## Install

Download the files from the [latest release](https://github.com/00shahaf/RadioPlanet/releases/latest).

**The app** needs [Flatpak with Flathub](https://flathub.org/setup). Open `RadioPlanet.flatpak` with your software app, or run:

```sh
flatpak install --user RadioPlanet.flatpak
```

**The widget** needs Plasma 6 and Qt Multimedia for Qt 6 (`qml6-module-qtmultimedia` on Debian and Ubuntu, `qt6-multimedia` or `qt6-qtmultimedia` on most others):

```sh
kpackagetool6 -t Plasma/Applet -i RadioPlanet.plasmoid
```

Then right-click the desktop, choose **Add or Manage Widgets**, and look for Radio Planet. To update it later, use `-u` instead of `-i`.

## Good to know

- Stations belong to their broadcasters. Some may be offline, or limited to their own country.
- Browsing and searching stations works without asking any website. If a station stops answering, Radio Planet asks [radio-browser.info](https://www.radio-browser.info) whether it has moved.
- Podcast charts and search come from Apple Podcasts.
- The widget's bars use Plasma's own volume control. Where that's missing, there are no bars, and everything else works.

Found a problem, or a station that's missing? [Open an issue](https://github.com/00shahaf/RadioPlanet/issues).

## Build it yourself

You need `flatpak`, `python3`, ImageMagick, the ISO codes package (`iso-codes`) and the GNOME 51 runtime:

```sh
flatpak install flathub org.gnome.Platform//51
./build.sh
```

Both files end up in `dist/`. `./install.sh` installs them; `./install.sh app` or `./install.sh widget` installs just one. To start from a fresh station list, run `python3 tools/get_stations.py` first.

| Folder | What's in it |
|---|---|
| `app/` | The app: Python, GTK 4, libadwaita and GStreamer |
| `widget/` | The widget: QML and Qt Multimedia |
| `tools/` | Makes the station lists for both |

## Made with AI

The code was written with Claude, an AI assistant, directed and tested by the author.

## License

Radio Planet is free software under the [GNU General Public License, version 3](LICENSE).

The station list comes from [radio-browser.info](https://www.radio-browser.info), with additions. Station and podcast names and logos belong to their owners and aren't covered by this license. If one of them is yours and you'd like it removed, please open an issue.

## Support

If you enjoy Radio Planet, you can [support it with a donation](https://www.paypal.com/ncp/payment/UP2TTYZWYGVGJ).
