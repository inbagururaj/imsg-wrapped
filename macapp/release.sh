#!/bin/bash
# Make the free downloadable release:
#
#   bash macapp/release.sh   -> dist/iMessage-Wrapped.zip
#                               dist/iMessage-Wrapped.zip.sha256
#
# The app is signed ad hoc and is not notarized. It is never launched here.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APP="$ROOT/build/release/iMessage Wrapped.app"
DIST="$ROOT/dist"
ZIP="iMessage-Wrapped.zip"

# Fails if anything in the bundle says who or where it was built.
check_private() {
    local found=0 text account name
    for text in "/Users/" "$HOME" "$ROOT"; do
        if LC_ALL=C grep -r -a -l -i -F -e "$text" "$1"; then
            echo "error: the files above contain a path on this Mac" >&2
            found=1
        fi
    done
    account="$(id -un)"
    for name in "$account" "$(id -F 2>/dev/null || true)" \
        "$(scutil --get ComputerName 2>/dev/null || true)" \
        "$(scutil --get LocalHostName 2>/dev/null || true)" \
        "$(git -C "$ROOT" config user.email 2>/dev/null || true)"; do
        [ -n "$name" ] || continue
        # Whole words only: a short account name may be part of a longer word.
        if LC_ALL=C grep -r -a -l -i -w -F -e "$name" "$1"; then
            echo "error: the files above name this Mac or its user" >&2
            found=1
        fi
    done
    if [ -n "$(find "$1" -name __pycache__ -o -name .DS_Store -o -name '._*')" ]; then
        echo "error: the bundle holds files that do not belong in it" >&2
        found=1
    fi
    return "$found"
}

bash "$ROOT/macapp/build.sh" --adhoc

echo "Checking for personal data..."
check_private "$APP"

mkdir -p "$DIST"
rm -f "$DIST/$ZIP" "$DIST/$ZIP.sha256"
STAGE="$(mktemp -d "$DIST/.stage.XXXXXX")"
trap 'rm -rf "${STAGE:?}"' EXIT

# ditto keeps the bundle intact; extended attributes of this Mac are left out.
ditto -c -k --norsrc --noextattr --noqtn --noacl --keepParent "$APP" "$STAGE/$ZIP"

echo "Checking that the zip extracts and verifies..."
ditto -x -k "$STAGE/$ZIP" "$STAGE/extracted"
COPY="$STAGE/extracted/iMessage Wrapped.app"
codesign --verify --deep --strict "$COPY"
diff -r "$APP" "$COPY"
test -x "$COPY/Contents/MacOS/iMessageWrapped"

mv "$STAGE/$ZIP" "$DIST/$ZIP"
(cd "$DIST" && shasum -a 256 "$ZIP" > "$ZIP.sha256" && shasum -a 256 -c "$ZIP.sha256")

VERSION="$(plutil -extract CFBundleShortVersionString raw "$APP/Contents/Info.plist")"
ARCHS="$(xcrun lipo -archs "$APP/Contents/MacOS/iMessageWrapped")"
case "$ARCHS" in
    *x86_64*arm64* | *arm64*x86_64*) KIND="universal (Apple silicon and Intel)" ;;
    arm64) KIND="Apple silicon only" ;;
    *) KIND="Intel only" ;;
esac
echo
echo "Release $VERSION, macOS 13 or later, $KIND"
echo "  dist/$ZIP"
echo "  dist/$ZIP.sha256"
echo "Signed ad hoc; not notarized."
