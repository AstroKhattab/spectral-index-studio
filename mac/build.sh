#!/bin/bash
# Builds "Spectral Index Studio.app": a native window plus a private Python with everything inside.
#   mac/build.sh                                   the app, for this Mac  -> mac/build/
#   mac/build.sh --test                            the same, with a test hook (never publish this one)
#   mac/build.sh --sign "Developer ID ..." --notary PROFILE --dmg     a download other people can open
# Needs: Xcode command line tools and uv. Nothing is deleted: an older build goes to the Trash.
set -euo pipefail
MAC="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(dirname "$MAC")"; BUILD="$MAC/build"; NAME="Spectral Index Studio"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$ROOT/src/spectral_index_studio/__init__.py")"; TS="$(date +%Y%m%d-%H%M%S)"
ID="-"; NOTARY=""; DMG=0; HOOK=()
while [ $# -gt 0 ]; do case "$1" in
  --sign) ID="$2"; shift 2;; --notary) NOTARY="$2"; shift 2;; --dmg) DMG=1; shift;; --test) HOOK=(-D TESTHOOK); shift;; *) echo "unknown option $1"; exit 2;; esac; done
say() { echo "==> $*"; }
to_trash() { if [ -e "$1" ]; then mv "$1" ~/.Trash/"$(basename "$1") $TS $RANDOM"; fi; }
WORK="$BUILD/work-$TS"; mkdir -p "$WORK"

# 1. Python with the packages. Made again only when the package list or the Python changes.
PYV=3.13; SRC="$(dirname "$(dirname "$(uv python find --managed-python $PYV)")")"; SRC="$(cd "$SRC" && pwd -P)"
KEY="$( { sed -n '/^dependencies/,/^]/p' "$ROOT/pyproject.toml"; basename "$SRC"; echo 4; } | shasum | cut -c1-10)"; RT="$BUILD/python-$KEY"
if [ ! -f "$RT/READY" ]; then
  say "building the private Python"
  FULL="$WORK/python"; cp -Rc "$SRC" "$FULL"
  uv pip compile -q --python-version $PYV --python-platform aarch64-apple-darwin "$ROOT/pyproject.toml" -o "$WORK/packages.txt"
  MACOSX_DEPLOYMENT_TARGET=13.0 uv pip install -q --python "$FULL/bin/python3" --break-system-packages --only-binary :all: --python-platform aarch64-apple-darwin -r "$WORK/packages.txt"
  L="/lib/python$PYV"       # without headers, Tk, IDLE and test suites (astropy imports its own tests folder at start)
  mkdir -p "$RT"
  rsync -a --exclude '__pycache__/' --exclude /include/ --exclude /share/ --exclude /lib/pkgconfig/ --exclude "$L/config-*" --exclude "$L/idlelib/" --exclude "$L/turtledemo/" --exclude "$L/test/" \
    --exclude "$L/tkinter/" --exclude "$L/lib-dynload/_tkinter*" --exclude '/lib/tcl*' --exclude '/lib/tk*' --exclude '/lib/itcl*' --exclude '/lib/thread*' --exclude '/lib/libtcl*' --exclude '/lib/libtk*' --exclude '/bin/idle*' --exclude '/bin/pip*' --exclude "$L/site-packages/pip/" --exclude "$L/site-packages/pip-*" --exclude "$L/ensurepip/" \
    --include "$L/site-packages/astropy/tests/" --exclude "$L/site-packages/**/tests/" "$FULL/" "$RT/"
  "$RT/bin/python3" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$RT/lib/python$PYV" >/dev/null || true
  touch "$RT/READY"
fi

# 2. The bundle
say "building version $VERSION"
APP="$BUILD/$NAME.app"; to_trash "$APP"; C="$APP/Contents"; mkdir -p "$C/MacOS" "$C/Resources"
swiftc -swift-version 5 -O "${HOOK[@]+"${HOOK[@]}"}" -target arm64-apple-macos13.0 -o "$C/MacOS/SpectralIndexStudio" "$MAC/App.swift" -framework Cocoa -framework WebKit
sed -e "s/__VERSION__/$VERSION/" -e "s/__BUILD__/$(date +%Y%m%d.%H%M)/" "$MAC/Info.plist" > "$C/Info.plist"; plutil -lint -s "$C/Info.plist"
SET="$WORK/AppIcon.iconset"; mkdir -p "$SET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$MAC/icon-1024.png" --out "$SET/icon_${s}x$s.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$MAC/icon-1024.png" --out "$SET/icon_${s}x$s@2x.png" >/dev/null
done
iconutil -c icns -o "$C/Resources/AppIcon.icns" "$SET"
cp -Rc "$RT" "$C/Resources/python"; cp "$ROOT/LICENSE" "$ROOT/CREDITS.md" "$C/Resources/"
SP="$C/Resources/python/lib/python$PYV/site-packages"
rsync -a --exclude '__pycache__' --exclude '.DS_Store' "$ROOT/src/spectral_index_studio" "$SP/"
"$C/Resources/python/bin/python3" -I -m compileall -q --invalidation-mode unchecked-hash "$SP/spectral_index_studio"

# 3. Sign, from the inside out
say "signing"
if [ "$ID" = "-" ]; then codesign --force --deep --sign - "$APP" 2>/dev/null; else
  S=(codesign --force --timestamp --options runtime --sign "$ID")
  find "$C/Resources/python" -type f \( -name '*.so' -o -name '*.dylib' -o -perm +111 \) -print0 | while IFS= read -r -d '' f; do
    case "$(file -b "$f")" in
      *Mach-O*executable*) "${S[@]}" --entitlements "$MAC/app.entitlements" "$f" 2>/dev/null ;;
      *Mach-O*) printf '%s\0' "$f" >> "$WORK/libraries" ;;
    esac
  done
  xargs -0 -n 20 -P 4 "${S[@]}" < "$WORK/libraries" 2>/dev/null
  "${S[@]}" --entitlements "$MAC/app.entitlements" "$APP" 2>/dev/null
fi
codesign --verify --deep --strict "$APP"
notarize() {   # $1 = file to send, $2 = item that gets the ticket
  say "Apple checks $(basename "$1")"
  local o; o="$(xcrun notarytool submit "$1" --keychain-profile "$NOTARY" --wait 2>&1)" || { echo "$o"; exit 1; }
  echo "$o" | grep -q "status: Accepted" || { echo "$o"; exit 1; }
  xcrun stapler staple -q "$2"
}
if [ -n "$NOTARY" ]; then ditto -c -k --keepParent "$APP" "$WORK/app.zip"; notarize "$WORK/app.zip" "$APP"; fi
say "$APP ($(du -sh "$APP" | cut -f1))"

# 4. Disk image
if [ $DMG = 1 ]; then
  D="$WORK/dmg"; OUT="$BUILD/SpectralIndexStudio-$VERSION-arm64.dmg"; mkdir -p "$D"
  cp -Rc "$APP" "$D/"; ln -s /Applications "$D/Applications"; cp "$MAC/How to install.txt" "$D/"; to_trash "$OUT"
  hdiutil create -quiet -volname "$NAME" -srcfolder "$D" -format ULMO "$OUT"
  [ "$ID" = "-" ] || codesign --force --timestamp --sign "$ID" "$OUT"
  [ -z "$NOTARY" ] || notarize "$OUT" "$OUT"
  (cd "$BUILD" && shasum -a 256 "$(basename "$OUT")" > "$(basename "$OUT").sha256")
  say "$OUT ($(du -h "$OUT" | cut -f1))"; cat "$OUT.sha256"
fi
to_trash "$WORK"
