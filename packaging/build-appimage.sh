#!/usr/bin/env bash
# Build AutoPad-x86_64.AppImage (the desktop app) in the project folder.
# Only needed after changing autopad_app.py, autopad_core.py or relay.py.
#
#   bash packaging/build-appimage.sh
#
# Needs python3 and an internet connection the first time. Downloads PySide6,
# PyInstaller and appimagetool into ~/.cache/autopad-build (nothing system-wide).
# Works on Fedora Workstation and Silverblue, or in a toolbox.
set -euo pipefail
root="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
cache="${XDG_CACHE_HOME:-$HOME/.cache}/autopad-build"
work="$cache/work"
out="$root/AutoPad-x86_64.AppImage"
[[ $(uname -m) == x86_64 ]] || { echo "This script builds x86_64 AppImages only." >&2; exit 1; }
mkdir -p "$cache"

echo "==> Python tools"
if [[ ! -x $cache/venv/bin/pyinstaller ]]; then
  python3 -m venv "$cache/venv"
  "$cache/venv/bin/pip" install --quiet --upgrade pip
fi
"$cache/venv/bin/pip" install --quiet 'pyside6-essentials>=6.5' 'pyinstaller>=6'

echo "==> appimagetool"
tool="$cache/appimagetool-x86_64.AppImage"
if [[ ! -x $tool ]]; then
  curl -fL --progress-bar -o "$tool.part" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
  chmod +x "$tool.part" && mv "$tool.part" "$tool"
fi

echo "==> Bundling the app"
rm -rf "$work"; mkdir -p "$work"
( cd "$root" && "$cache/venv/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --name AutoPad --windowed --onedir \
    --distpath "$work/dist" --workpath "$work/build" --specpath "$work" \
    --add-data "$root/packaging/autopad.png:packaging" \
    --exclude-module tkinter \
    --exclude-module PySide6.QtNetwork --exclude-module PySide6.QtQml --exclude-module PySide6.QtQuick \
    autopad_app.py )

"$cache/venv/bin/python" "$root/packaging/prune_bundle.py" "$work/dist/AutoPad"

echo "==> Making the AppImage"
app="$work/AutoPad.AppDir"
mkdir -p "$app/usr/bin"
cp -a "$work/dist/AutoPad/." "$app/usr/bin/"
cp "$root/packaging/autopad.png" "$app/autopad.png"
cp "$root/packaging/autopad.png" "$app/.DirIcon"
cat > "$app/autopad.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=AutoPad
Comment=Send a controller from this PC to the Switch 2 through the ESP32-S3
Exec=AutoPad
Icon=autopad
Terminal=false
Categories=Game;Utility;
EOF
cat > "$app/AppRun" <<'EOF'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
exec "$here/usr/bin/AutoPad" "$@"
EOF
chmod +x "$app/AppRun"

rm -f "$out"
# APPIMAGE_EXTRACT_AND_RUN lets appimagetool run without FUSE (e.g. in a toolbox).
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$app" "$out" 2>&1 \
  | grep -vE 'appimage.github.io|crowd-sourced|consider submitting|central directory|^$' || true
chmod +x "$out"
echo "==> Built $out ($(du -h "$out" | cut -f1))"
