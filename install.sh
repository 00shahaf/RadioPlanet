#!/bin/sh
# Installs (or updates) for this user: ./install.sh app | widget | (nothing: both)
set -e
cd "$(dirname "$0")"
case "${1:-both}" in app|both)
    flatpak install --user -y --reinstall dist/RadioPlanet.flatpak ;;
esac
case "${1:-both}" in widget|both)
    kpackagetool6 -t Plasma/Applet -u dist/RadioPlanet.plasmoid 2>/dev/null || kpackagetool6 -t Plasma/Applet -i dist/RadioPlanet.plasmoid ;;
esac
