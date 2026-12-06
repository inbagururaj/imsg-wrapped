#!/bin/bash
# Build "iMessage Wrapped.app" with swiftc; no Xcode project.
#
#   bash macapp/build.sh           -> build/iMessage Wrapped.app
#   bash macapp/build.sh --debug   -> build/debug/iMessage Wrapped.app
#
# A debug build only runs on synthetic data given with --db and --contacts.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MAC="$ROOT/macapp"
BUNDLE_ID="com.inbagururaj.imessagewrapped"
OUT="$ROOT/build"
FLAGS=(-O)

case "${1:-}" in
    "") ;;
    --debug) OUT="$ROOT/build/debug"; FLAGS=(-Onone -D DEBUG) ;;
    *) echo "usage: bash macapp/build.sh [--debug]" >&2; exit 2 ;;
esac

APP="$OUT/iMessage Wrapped.app"
mkdir -p "$OUT"
STAGE="$(mktemp -d "$OUT/.stage.XXXXXX")"
trap 'rm -rf "${STAGE:?}"' EXIT
NEW="$STAGE/iMessage Wrapped.app"
mkdir -p "$NEW/Contents/MacOS" "$NEW/Contents/Resources/imw"

echo "Compiling..."
xcrun --sdk macosx swiftc \
    -swift-version 5 -parse-as-library "${FLAGS[@]}" \
    -target "$(uname -m)-apple-macos13.0" \
    -module-name iMessageWrapped \
    -o "$NEW/Contents/MacOS/iMessageWrapped" \
    "$MAC"/Sources/*.swift

# Only the files the backend needs; -X leaves extended attributes behind.
cp -X "$MAC/Info.plist" "$NEW/Contents/Info.plist"
cp -X "$ROOT/wrapped.py" "$NEW/Contents/Resources/"
cp -X "$ROOT"/imw/*.py "$ROOT/imw/template.html" "$ROOT/imw/soundtrack.js" \
    "$ROOT/imw/share.js" "$NEW/Contents/Resources/imw/"
xattr -cr "$NEW"

IDENTITY="$(security find-identity -v -p codesigning \
    | awk '/"Apple Development/ { print $2; exit }')"
if [ -n "$IDENTITY" ]; then
    codesign --force --sign "$IDENTITY" --identifier "$BUNDLE_ID" "$NEW"
    SIGNED="$(security find-identity -v -p codesigning \
        | sed -n 's/.*"\(Apple Development[^"]*\)".*/\1/p' | head -n 1)"
else
    codesign --force --sign - --identifier "$BUNDLE_ID" "$NEW"
    SIGNED="ad hoc (no Apple Development identity found)"
fi
codesign --verify --strict "$NEW"

rm -rf "${APP:?}"
mv "$NEW" "$APP"

echo "Built: $APP"
echo "Signed: $SIGNED"
if [ -z "$IDENTITY" ]; then
    cat <<'NOTE'
Note: an ad hoc signature identifies only this exact build. After rebuilding
with any change, macOS may treat the app as new: in System Settings > Privacy &
Security > Full Disk Access, remove iMessage Wrapped and add it again (or
switch it off and on), then reopen the app.
NOTE
fi
