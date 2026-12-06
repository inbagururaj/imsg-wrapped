"""The parts of the macOS app that can be checked without building it."""
import os
import plistlib
import re
import unittest

import wrapped
from imw import render

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAC = os.path.join(ROOT, "macapp")


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as handle:
        return handle.read()


class AppSourceTests(unittest.TestCase):
    def test_exit_codes_match_the_backend(self):
        swift = read("macapp", "Sources", "Backend.swift")
        codes = {name: int(value) for name, value in re.findall(
            r"static let (\w+): Int32 = (\d+)", swift)}
        self.assertEqual(codes, {
            "success": wrapped.EXIT_OK, "noAccess": wrapped.EXIT_NO_ACCESS,
            "notSetUp": wrapped.EXIT_NOT_SET_UP})

    def test_backend_is_run_quietly(self):
        swift = read("macapp", "Sources", "Backend.swift")
        self.assertIn('"--non-interactive"', swift)
        self.assertIn('"PYTHONDONTWRITEBYTECODE": "1"', swift)
        self.assertIn("process.standardOutput = FileHandle.nullDevice", swift)
        self.assertIn('"/usr/bin/python3"', swift)

    def test_the_story_may_play_sound(self):
        self.assertIn(
            "configuration.mediaTypesRequiringUserActionForPlayback = []",
            read("macapp", "Sources", "StoryWebView.swift"))

    def test_the_app_bundles_everything_the_story_is_made_of(self):
        build = read("macapp", "build.sh")
        for path in (render.TEMPLATE_PATH, render.SOUNDTRACK_PATH,
                     render.SHARE_PATH):
            self.assertIn('"$ROOT/imw/%s"' % os.path.basename(path), build)

    def test_the_story_has_one_narrow_way_out(self):
        view = read("macapp", "Sources", "StoryWebView.swift")
        self.assertEqual(view.count("addScriptMessageHandler"), 1)
        handler = read("macapp", "Sources", "ImageExport.swift")
        self.assertIn('static let name = "imageExport"', handler)
        self.assertIn("webkit.messageHandlers.imageExport",
                      read("imw", "share.js"))
        # Nothing is done before the request is checked.
        self.assertIn("ExportRequest.parse(message.body)", handler)
        self.assertEqual(handler.count("message.body"), 1)
        rules = read("macapp", "Sources", "ExportRequest.swift")
        self.assertIn("fields.count == 2", rules)
        self.assertIn("maximumBytes = 12 * 1024 * 1024", rules)

    def test_sources_never_log(self):
        sources = os.path.join(MAC, "Sources")
        for name in os.listdir(sources):
            self.assertNotRegex(
                read("macapp", "Sources", name),
                r"\b(?:print|NSLog|os_log|debugPrint)\(|\bLogger\(", name)

    def test_bundle_identifier(self):
        with open(os.path.join(MAC, "Info.plist"), "rb") as handle:
            info = plistlib.load(handle)
        self.assertEqual(info["CFBundleIdentifier"],
                         "com.inbagururaj.imessagewrapped")
        self.assertIn('BUNDLE_ID="com.inbagururaj.imessagewrapped"',
                      read("macapp", "build.sh"))

    def test_build_output_is_ignored(self):
        ignored = read(".gitignore").splitlines()
        self.assertIn("build/", ignored)
        self.assertIn("dist/", ignored)

    def test_the_release_is_signed_ad_hoc(self):
        self.assertIn('build.sh" --adhoc', read("macapp", "release.sh"))
        build = read("macapp", "build.sh")
        # The keychain is searched only when not asked for an ad hoc build.
        self.assertIn('IDENTITY=""\nif [ -z "$ADHOC" ]; then\n'
                      '    IDENTITY="$(security find-identity', build)

    def test_release_notes_match_the_app(self):
        with open(os.path.join(MAC, "Info.plist"), "rb") as handle:
            version = plistlib.load(handle)["CFBundleShortVersionString"]
        self.assertIn("# iMessage Wrapped %s\n" % version,
                      read("docs", "RELEASE_NOTES.md"))

    def test_the_download_never_asks_to_weaken_macos(self):
        for parts in (("README.md",), ("docs", "RELEASE_NOTES.md")):
            text = read(*parts)
            self.assertIn("not notarized by Apple", text)
            self.assertNotRegex(text, r"xattr|spctl|com\.apple\.quarantine")


if __name__ == "__main__":
    unittest.main()
