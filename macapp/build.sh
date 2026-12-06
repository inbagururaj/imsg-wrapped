#!/bin/bash
# Build "iMessage Wrapped.app" with swiftc; no Xcode project.
#
#   bash macapp/build.sh           -> build/iMessage Wrapped.app
#   bash macapp/build.sh --debug   -> build/debug/iMessage Wrapped.app
#   bash macapp/build.sh --adhoc   -> build/release/iMessage Wrapped.app
#
# A debug build only runs on synthetic data given with --db and --contacts.
# An --adhoc build is the one to give away (see release.sh): signed ad hoc
# without looking in the keychain, stripped, and universal if the toolchain can.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MAC="$ROOT/macapp"
BUNDLE_ID="com.inbagururaj.imessagewrapped"
OUT="$ROOT/build"
FLAGS=(-O)
ADHOC=""

case "${1:-}" in
    "") ;;
    --debug) OUT="$ROOT/build/debug"; FLAGS=(-Onone -D DEBUG) ;;
    --adhoc) OUT="$ROOT/build/release"; ADHOC=1 ;;
    *) echo "usage: bash macapp/build.sh [--debug | --adhoc]" >&2; exit 2 ;;
esac

APP="$OUT/iMessage Wrapped.app"
mkdir -p "$OUT"
STAGE="$(mktemp -d "$OUT/.stage.XXXXXX")"
trap 'rm -rf "${STAGE:?}"' EXIT
NEW="$STAGE/iMessage Wrapped.app"
mkdir -p "$NEW/Contents/MacOS" "$NEW/Contents/Resources/imw"

# compile ARCH OUTPUT. Sources are named relative to the repository, so that no
# path on this Mac ends up in the binary.
compile() {
    (cd "$ROOT" && xcrun --sdk macosx swiftc \
        -swift-version 5 -parse-as-library "${FLAGS[@]}" \
        -target "$1-apple-macos13.0" \
        -module-name iMessageWrapped \
        -o "$2" \
        macapp/Sources/*.swift)
}

echo "Compiling..."
BINARY="$NEW/Contents/MacOS/iMessageWrapped"
if [ -z "$ADHOC" ]; then
    compile "$(uname -m)" "$BINARY"
else
    HOST="$(uname -m)"
    if [ "$HOST" = arm64 ]; then OTHER=x86_64; else OTHER=arm64; fi
    compile "$HOST" "$STAGE/$HOST"
    if compile "$OTHER" "$STAGE/$OTHER"; then
        xcrun lipo -create "$STAGE/$HOST" "$STAGE/$OTHER" -output "$BINARY"
    else
        echo "This toolchain cannot build for $OTHER: building for $HOST only." >&2
        cp "$STAGE/$HOST" "$BINARY"
    fi
    # Debug symbol entries name the compiler's temporary files.
    xcrun strip -S -x "$BINARY"
fi

# Only the files the backend needs; -X leaves extended attributes behind.
cp -X "$MAC/Info.plist" "$NEW/Contents/Info.plist"
cp -X "$ROOT/wrapped.py" "$NEW/Contents/Resources/"
cp -X "$ROOT"/imw/*.py "$ROOT/imw/template.html" "$ROOT/imw/soundtrack.js" \
    "$ROOT/imw/share.js" "$NEW/Contents/Resources/imw/"
xattr -cr "$NEW"

IDENTITY=""
if [ -z "$ADHOC" ]; then
    IDENTITY="$(security find-identity -v -p codesigning \
        | awk '/"Apple Development/ { print $2; exit }')"
fi
if [ -n "$IDENTITY" ]; then
    codesign --force --sign "$IDENTITY" --identifier "$BUNDLE_ID" "$NEW"
    SIGNED="$(security find-identity -v -p codesigning \
        | sed -n 's/.*"\(Apple Development[^"]*\)".*/\1/p' | head -n 1)"
else
    codesign --force --sign - --identifier "$BUNDLE_ID" "$NEW"
    if [ -n "$ADHOC" ]; then
        SIGNED="ad hoc (as asked)"
    else
        SIGNED="ad hoc (no Apple Development identity found)"
    fi
fi
codesign --verify --strict "$NEW"

rm -rf "${APP:?}"
mv "$NEW" "$APP"

echo "Built: $APP"
echo "Signed: $SIGNED"
if [ -z "$IDENTITY" ] && [ -z "$ADHOC" ]; then
    cat <<'NOTE'
Note: an ad hoc signature identifies only this exact build. After rebuilding
with any change, macOS may treat the app as new: in System Settings > Privacy &
Security > Full Disk Access, remove iMessage Wrapped and add it again (or
switch it off and on), then reopen the app.
NOTE
fi
