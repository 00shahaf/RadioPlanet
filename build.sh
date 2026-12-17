#!/bin/sh
# Builds dist/RadioPlanet.flatpak and dist/RadioPlanet.plasmoid. Needs flatpak, python3, ImageMagick and the GNOME 51 runtime
# (flatpak install flathub org.gnome.Platform//51).
set -e
cd "$(dirname "$0")"
ID=io.github._00shahaf.RadioPlanet
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
python3 tools/gen_data.py
rm -rf dist; mkdir dist
B="$WORK/build"
flatpak build-init "$B" $ID org.gnome.Platform org.gnome.Platform 51
F="$B/files"
mkdir -p "$F/bin" "$F/lib/radio-world" "$F/share/applications" "$F/share/metainfo"
cp -r app/radioworld "$F/lib/radio-world/"
rm -rf "$F/lib/radio-world/radioworld/__pycache__"
cp -r app/data/icons "$F/share/"
cp app/data/$ID.desktop "$F/share/applications/"
cp app/data/$ID.metainfo.xml "$F/share/metainfo/"
mkdir -p "$F/share/licenses/$ID"; cp LICENSE "$F/share/licenses/$ID/"
cat > "$F/bin/radio-world" <<'R'
#!/usr/bin/python3
import sys
sys.path.insert(0, "/app/lib/radio-world")
from radioworld.main import main
sys.exit(main())
R
chmod +x "$F/bin/radio-world"
flatpak build "$B" python3 -m compileall -q /app/lib/radio-world
flatpak build-finish "$B" --command=radio-world --share=network --share=ipc --socket=wayland --socket=fallback-x11 \
    --socket=pulseaudio --device=dri
flatpak build-export "$WORK/repo" "$B" stable
flatpak build-bundle "$WORK/repo" dist/RadioPlanet.flatpak $ID stable --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo
python3 - <<'P'
import os, zipfile
with zipfile.ZipFile("dist/RadioPlanet.plasmoid", "w", zipfile.ZIP_DEFLATED) as z:
    for folder, _, files in os.walk("widget"):
        for f in sorted(files):
            if f.endswith(".docx"):  # the publishing guide is for the owner only
                continue
            p = os.path.join(folder, f)
            z.write(p, os.path.relpath(p, "widget"))
    z.write("LICENSE", "LICENSE")
P
ls -lh dist
