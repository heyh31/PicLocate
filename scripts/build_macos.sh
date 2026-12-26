#!/bin/bash
# Build a local macOS test image. Use a clean venv with the build extra installed.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$(uname -s)" != Darwin || $# -ne 1 ]]; then
    echo "Usage on macOS: scripts/build_macos.sh path/to/Image-ExifTool-VERSION" >&2
    exit 1
fi

source_dir="$1"
python="${PYTHON:-python3}"
arch="$("$python" -c 'import platform; print(platform.machine())')"
version="$("$python" -c 'from geolocate import __version__; print(__version__)')"
/usr/bin/perl "$source_dir/exiftool" -ver
mkdir -p dist build
stage="$(mktemp -d "$PWD/build/piclocate.XXXXXX")"
trap 'rm -rf "$stage"' EXIT

# Allowlist only the runtime files, without macOS metadata or sample photos.
mkdir -p "$stage/vendor" "$stage/image" "$stage/PicLocate.iconset" "$stage/notices"
export COPYFILE_DISABLE=1
cp LICENSE "$stage/notices/PicLocate.txt"
cp LICENSE "$stage/image/LICENSE.txt"
cp "$source_dir/exiftool" "$source_dir/README" "$stage/vendor/"
rsync -a --exclude='.DS_Store' --exclude='._*' "$source_dir/lib" "$stage/vendor/"

stdlib="$("$python" -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')"
if [[ -f "$stdlib/LICENSE.txt" ]]; then
    cp "$stdlib/LICENSE.txt" "$stage/notices/Python.txt"
fi
if [[ -n "${PICLOCATE_RUNTIME_NOTICES:-}" ]]; then
    cp "$PICLOCATE_RUNTIME_NOTICES" "$stage/notices/Runtime.txt"
fi
for size in 16 32 128 256 512; do
    base="$stage/PicLocate.iconset/icon_${size}x${size}"
    sips -s format png -Z "$size" geolocate/web/piclocate.svg --out "$base.png" >/dev/null
    sips -s format png -Z "$((2 * size))" geolocate/web/piclocate.svg --out "$base@2x.png" >/dev/null
done
iconutil -c icns "$stage/PicLocate.iconset"

xcrun swiftc -O -emit-library -framework Cocoa -framework WebKit \
    -target "$arch-apple-macosx12.0" geolocate/native/Locate.swift -o "$stage/Locate.dylib"
mkdir "$stage/web"
rsync -a --exclude='.DS_Store' --exclude='._*' "$PWD/geolocate/web/" "$stage/web/"

"$python" -m PyInstaller --windowed --onedir --name PicLocate --noupx --collect-all tzdata \
    --osx-bundle-identifier org.piclocate.desktop --icon "$stage/PicLocate.icns" \
    --specpath "$stage" --workpath "$stage/work" --distpath "$stage/dist" \
    --exclude-module tkinter --exclude-module geolocate.ui --exclude-module webview \
    --add-binary "$stage/Locate.dylib:geolocate/native" \
    --add-data "$stage/web:geolocate/web" \
    --add-data "$stage/vendor:vendor" --add-data "$stage/notices:notices" \
    "$PWD/app.py"

app="$stage/image/PicLocate.app"
mv "$stage/dist/PicLocate.app" "$app"
# Match Finder's version to the About pane, then renew the local signature.
plutil -replace CFBundleShortVersionString -string "$version" "$app/Contents/Info.plist"
plutil -replace CFBundleVersion -string "$version" "$app/Contents/Info.plist"
codesign --force --sign - "$app"
codesign --verify --deep --strict "$app"
# Make sure the app starts without Homebrew, an activated venv or a local ExifTool.
env -u LOCATE_EXIFTOOL -u PYTHONPATH -u PYTHONHOME PYTHONTZPATH="" PATH=/usr/bin:/bin \
    "$app/Contents/MacOS/PicLocate" --check
ln -s /Applications "$stage/image/Applications"
dmg="dist/PicLocate-macOS-$arch.dmg"
hdiutil create -volname PicLocate -srcfolder "$stage/image" -format UDZO -ov "$dmg"
hdiutil verify "$dmg"
echo "Built $dmg"
