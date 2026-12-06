"""Pictures of the cards, and the buttons that make them. Synthetic data only.

The clipboard, the share sheet and the macOS app are stand-ins, so that nothing
of yours is touched. Saving really downloads, into a temporary folder.

Needs Google Chrome (or IMW_CHROME); skipped without it.
"""
import base64
import json
import os
import struct
import tempfile
import time
import unittest

from tests import browser
from tests.test_sound import HELPERS, SoundCase
from tests.test_story import LONG_NAME

# Every string a picture is drawn with.
SPY = """
window.drawn = [];
(function () {
  var fill = CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText = function (text) {
    window.drawn.push(String(text));
    return fill.apply(this, arguments);
  };
})();
"""

# A browser with a clipboard and a share sheet.
EXTRAS = """
window.copied = [];
window.shared = [];
Object.defineProperty(navigator, "clipboard", { configurable: true, value: {
  write: function (items) { window.copied.push(items[0]); return Promise.resolve(); } } });
Object.defineProperty(navigator, "canShare", { configurable: true, value: function () { return true; } });
Object.defineProperty(navigator, "share", { configurable: true, value: function (data) {
  window.shared.push(data);
  return new Promise(function (done, fail) { window.endShare = done; window.failShare = fail; });
} });
"""

NOTHING = """
Object.defineProperty(navigator, "clipboard", { configurable: true, value: undefined });
Object.defineProperty(navigator, "canShare", { configurable: true, value: undefined });
Object.defineProperty(navigator, "share", { configurable: true, value: undefined });
"""

# The macOS app's handler.
APP = """
window.posted = [];
window.webkit = { messageHandlers: { imageExport: { postMessage: function (body) {
  window.posted.push(body);
  return new Promise(function (done, fail) { window.answer = done; window.refuse = fail; });
} } } };
"""


def png_size(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR"
    return struct.unpack(">II", data[16:24])


class ShareCase(SoundCase):
    def open(self, extras=EXTRAS, **options):
        super().open(helpers=False, sound=browser.FAKE_AUDIO + SPY + extras,
                     **options)
        self.run_js(HELPERS + "true")

    def go(self, name):
        self.run_js("window.story.show(%d)" % self.cards.index(name))

    def menu(self, action):
        self.press('#menu [data-action="%s"]' % action)

    def final(self, action):
        self.press('#finale [data-action="%s"]' % action)

    def status(self, box="menu"):
        return self.run_js(
            "document.querySelector('#%s .status').textContent" % box)

    def wait_status(self, text, box="menu"):
        self.chrome.wait(
            "document.querySelector('#%s .status').textContent === %s"
            % (box, json.dumps(text)), 5)

    def offered(self, box):
        return self.run_js(
            "Array.from(document.querySelectorAll('#%s [data-action]'),"
            " function (b) { return b.getAttribute('data-action'); })" % box)

    def image(self, name, hide=False):
        """(the PNG's bytes, the strings drawn on it)."""
        address, drawn = self.run_js(
            "window.drawn = []; [window.story.image(%d, %s), window.drawn]"
            % (self.cards.index(name), json.dumps(hide)))
        head, text = address.split(",", 1)
        self.assertEqual(head, "data:image/png;base64")
        return base64.b64decode(text), drawn


class PictureTests(ShareCase):
    def test_every_card_is_1080_by_1920(self):
        self.open()
        pictures = set()
        for name in self.cards:
            for hide in (False, True):
                if hide and name == "words":
                    continue  # left out while names are hidden
                data, drawn = self.image(name, hide)
                self.assertEqual(png_size(data), (1080, 1920), name)
                self.assertTrue(drawn, name)
                pictures.add(data)
        self.assertGreaterEqual(len(pictures), len(self.cards))

    def test_a_picture_has_the_finished_card(self):
        self.open()
        copy = self.run_js(
            "JSON.parse(document.getElementById('data').textContent).copy")
        for name in self.cards:
            self.go(name)  # mid-countdown: the picture is of the end
            _, drawn = self.image(name)
            text = " ".join(drawn)
            for word in copy[name]["headline"].split():
                self.assertIn(word, text, name)
            if "teaser" in copy[name]:
                self.assertNotIn(copy[name]["teaser"], text, name)
            self.assertNotIn("to skip", text)
        _, drawn = self.image("total")
        self.assertIn("{:,}".format(self.result["totals"]["total"]), drawn)

    def test_long_names_break_between_their_parts(self):
        self.open()
        drawn = self.image("three_am")[1]
        text = "\n".join(drawn)
        for part in LONG_NAME.replace("-", "- ").split():
            self.assertIn(part, text)

    def test_the_card_gradient_is_used(self):
        self.open()
        # The policy lets no image element load, so the PNG is decoded directly.
        corner = """(function () {
          var text = atob(window.story.image(%d, false).split(',')[1]);
          var bytes = Uint8Array.from(text, function (c) { return c.charCodeAt(0); });
          return createImageBitmap(new Blob([bytes], { type: 'image/png' }))
            .then(function (picture) {
              var canvas = document.createElement('canvas');
              canvas.width = canvas.height = 1;
              var context = canvas.getContext('2d');
              context.drawImage(picture, 4, 4, 1, 1, 0, 0, 1, 1);
              return Array.from(context.getImageData(0, 0, 1, 1).data);
            });
        })()"""
        # The intro runs from violet to pink, 3 AM from near black.
        violet = self.run_js(corner % 0)
        night = self.run_js(corner % self.cards.index("three_am"))
        for got, want in zip(violet, (123, 47, 247, 255)):
            self.assertAlmostEqual(got, want, delta=6)
        self.assertLess(sum(night[:3]), 80)


class ButtonTests(ShareCase):
    def assert_unmoved(self, card, filled):
        self.assertEqual(self.card(), card)
        self.assert_bars(self.cards.index(card), filled)

    def test_every_card_has_a_way_to_share(self):
        self.open()
        for index, name in enumerate(self.cards):
            self.go(name)
            last = index == len(self.cards) - 1
            self.assertEqual(self.shown("#share"), not last, name)
            self.assertEqual(self.shown("#finale"), last, name)
        self.assertEqual(self.offered("finale"), ["copy", "save", "share"])
        self.assertTrue(self.shown("#finale .hide"))
        self.assertIsNone(self.run_js("document.querySelector('#menu input')"))

    def test_the_menu_pauses_and_nothing_in_it_skips(self):
        self.open()
        self.go("contacts")
        self.tick(3000)
        self.press("#share")
        self.assertTrue(self.shown("#veil"))
        self.assertTrue(self.paused())
        self.assert_silent()  # lets 30 s pass
        self.assert_unmoved("contacts", .3)
        for action in (lambda: self.menu("copy"), lambda: self.menu("save"),
                       lambda: self.press("#menu h2"),
                       lambda: self.press("#menu .status"),
                       lambda: self.chrome.key("ArrowRight"),
                       lambda: self.chrome.key("ArrowLeft")):
            action()
            self.assert_unmoved("contacts", .3)
            self.assertTrue(self.paused())
        self.press("#menu .close")
        self.assertFalse(self.shown("#veil"))
        self.assertFalse(self.paused())
        self.assert_playing("contacts")
        self.assert_unmoved("contacts", .3)
        self.tick(7100)
        self.assertEqual(self.card(), self.cards[self.cards.index("contacts") + 1])

    def test_ways_to_close_the_menu(self):
        self.open()
        self.go("groups")
        for close in (lambda: self.chrome.key("Escape"),
                      lambda: (  # beside the menu
                          self.chrome.mouse("mousePressed", 400, 60),
                          self.chrome.mouse("mouseReleased", 400, 60)),
                      lambda: (self.run_js(
                          "document.querySelector('#menu .close').focus()"),
                          self.chrome.key("Enter"))):
            self.press("#share")
            self.assertTrue(self.shown("#veil"))
            close()
            self.assertFalse(self.shown("#veil"))
            self.assertFalse(self.paused())
            self.assertEqual(self.card(), "groups")

    def test_the_keyboard_can_work_the_buttons(self):
        self.open()
        self.go("words")
        self.run_js("document.getElementById('share').focus()")
        self.chrome.key("Enter")
        self.assertTrue(self.shown("#veil"))
        self.run_js(
            "document.querySelector('#menu [data-action=copy]').focus()")
        self.chrome.key("Space")
        self.assertEqual(self.run_js("window.copied.length"), 1)
        self.assertEqual(self.card(), "words")

    def test_sharing_before_the_story_starts_leaves_it_waiting(self):
        self.open(start=False)
        self.press("#share")
        self.menu("save")
        self.press("#menu .close")
        self.tick(30000)
        self.assertTrue(self.shown("#start"))
        self.assert_bars(0)

    def test_the_final_controls_never_skip(self):
        self.open()
        self.go("summary")
        self.tick(2000)
        for action in (lambda: self.final("copy"), lambda: self.final("save"),
                       lambda: self.press("#finale .hide"),
                       lambda: self.press("#finale .status")):
            action()
            self.assert_unmoved("summary", .2)
            self.assertFalse(self.paused())
        # A click left the keyboard to the story.
        self.chrome.key("ArrowLeft")
        self.assertEqual(self.card(), self.cards[-2])
        # After the end, too.
        self.go("summary")
        self.tick(10100)
        self.final("copy")
        self.assertTrue(self.replay_shown())
        self.assertEqual(self.card(), "summary")

    def test_the_story_waits_for_the_share_sheet(self):
        self.open()
        for box in ("finale", "menu"):
            with self.subTest(box):
                card = "summary" if box == "finale" else "emojis"
                self.go(card)
                self.tick(2000)
                if box == "menu":
                    self.press("#share")
                self.press('#%s [data-action="share"]' % box)
                self.assertTrue(self.paused())
                self.assertTrue(self.run_js(
                    "document.querySelector('#%s [data-action]').disabled" % box))
                self.assert_silent()
                self.assert_unmoved(card, .2)
                self.run_js("window.endShare()")
                self.wait_status("Shared.", box)
                self.assertEqual(self.paused(), box == "menu")
        name, kind = self.run_js(
            "[window.shared[0].files[0].name, window.shared[0].files[0].type]")
        self.assertEqual((name, kind),
                         ("imessage-wrapped-2025-summary.png", "image/png"))

    def test_a_click_that_dismisses_the_sheet_does_not_skip(self):
        self.open()
        self.go("summary")
        self.final("share")
        for x in (400, 40):
            self.tap(x, held=20)
            self.assertEqual(self.card(), "summary")
            self.assertTrue(self.paused())
        self.run_js("window.endShare()")
        self.wait_status("Shared.", "finale")
        self.tap(40, held=20)
        self.assertEqual(self.card(), self.cards[-2])

    def test_a_cancelled_or_failed_share(self):
        self.open()
        self.go("summary")
        self.final("share")
        self.run_js("window.failShare(new DOMException('no', 'AbortError'))")
        self.chrome.wait("!document.querySelector('#finale button').disabled", 5)
        self.assertEqual(self.status("finale"), "")
        self.final("share")
        self.run_js("window.failShare(new Error('broke'))")
        self.chrome.wait("!document.querySelector('#finale button').disabled", 5)
        self.assertIn("didn't work", self.status("finale"))
        self.assertFalse(self.paused())

    def test_moving_on_forgets_a_sheet_that_never_answers(self):
        self.open()
        self.go("summary")
        self.final("share")
        self.chrome.key("ArrowLeft")
        self.assertFalse(self.paused())
        self.assertFalse(self.run_js(
            "document.querySelector('#finale button').disabled"))
        self.run_js("window.endShare()")
        self.assertFalse(self.paused())

    def test_copy_puts_a_png_on_the_clipboard(self):
        self.open()
        self.go("summary")
        self.final("copy")
        self.wait_status("Copied.", "finale")
        width = self.run_js(
            "window.copied[0].getType('image/png').then(function (blob) {"
            " return createImageBitmap(blob); }).then(function (b) {"
            " return [b.width, b.height]; })")
        self.assertEqual(width, [1080, 1920])

    def test_save_png_downloads(self):
        with tempfile.TemporaryDirectory() as folder:
            self.chrome.send(
                "Browser.setDownloadBehavior", session=False,
                behavior="allow", downloadPath=folder)
            self.open(extras=NOTHING)
            self.go("reply")
            self.press("#share")
            self.menu("save")
            path = os.path.join(folder, "imessage-wrapped-2025-reply.png")
            deadline = time.monotonic() + 8
            while not os.path.exists(path) and time.monotonic() < deadline:
                time.sleep(.05)
            with open(path, "rb") as handle:
                self.assertEqual(png_size(handle.read()), (1080, 1920))
            self.assertEqual(self.card(), "reply")

    def test_what_the_browser_cannot_do_is_left_out_and_explained(self):
        self.open(extras=NOTHING)
        for box in ("menu", "finale"):
            self.assertEqual(self.offered(box), ["save"])
            self.assertEqual(
                self.status(box),
                "This browser can't copy or share pictures; Save PNG works.")

    def test_settled_cards_show_no_buttons(self):
        self.open()
        for name in ("contacts", "summary"):
            self.go(name)
            self.run_js("window.story.settle()")
            for selector in ("#share", "#finale", "#veil"):
                self.assertFalse(self.shown(selector), (name, selector))

    def test_the_controls_never_cover_a_card(self):
        self.open()
        for hidden in (False, True):
            if hidden:
                self.run_js("document.querySelector('.hide input').click()")
            self.check_the_controls(hidden)

    def check_the_controls(self, hidden):
        for index, name in enumerate(self.cards):
            if hidden and name == "words":
                continue  # left out
            overlap = self.run_js("""(function () {
              window.story.show(%d); window.story.settle();
              var stage = document.getElementById('stage');
              stage.classList.remove('settled');
              var replay = document.getElementById('replay');
              var last = !document.getElementById('finale').hidden;
              replay.hidden = !last;
              var content = document.querySelector('.card.active .content')
                .getBoundingClientRect();
              function box(id) { return document.getElementById(id).getBoundingClientRect(); }
              function meet(a, b) {
                return a.width > 0 && b.width > 0 && a.left < b.right &&
                  b.left < a.right && a.top < b.bottom && b.top < a.bottom;
              }
              var found = ['share', 'mute', 'finale'].filter(function (id) {
                return meet(box(id), content);
              });
              if (last && meet(box('finale'), box('replay'))) { found.push('replay'); }
              if (last && meet(box('finale'), box('mute'))) { found.push('mute'); }
              replay.hidden = true;
              stage.classList.add('settled');
              return found;
            })()""" % index)
            self.assertEqual(overlap, [], (name, hidden))


class AppTests(ShareCase):
    """The page as the macOS app sees it."""

    def test_everything_goes_through_the_app(self):
        self.open(extras=NOTHING + APP)
        self.assertEqual(self.offered("finale"), ["copy", "save", "share"])
        self.go("contacts")
        self.press("#share")
        for action, reply, said in (("copy", "copied", "Copied."),
                                    ("save", "saved", "Saved."),
                                    ("share", "cancelled", "")):
            self.menu(action)
            body = self.run_js("window.posted[window.posted.length - 1]")
            self.assertEqual(sorted(body), ["action", "png"])
            self.assertEqual(body["action"], action)
            self.assertEqual(
                png_size(base64.b64decode(body["png"], validate=True)),
                (1080, 1920))
            self.run_js("window.answer('%s')" % reply)
            self.chrome.wait(
                "!document.querySelector('#menu button').disabled", 5)
            self.assertEqual(self.status(), said)
        self.assertEqual(self.run_js("window.posted.length"), 3)

    def test_the_story_waits_for_the_apps_dialogs(self):
        self.open(extras=APP)
        self.go("summary")
        self.tick(1000)  # past the last card's fade
        self.final("copy")
        self.assertFalse(self.paused())  # a copy opens nothing
        self.run_js("window.answer('copied')")
        self.wait_status("Copied.", "finale")
        self.final("save")
        self.assertTrue(self.paused())
        self.assert_silent()
        self.run_js("window.answer('saved')")
        self.wait_status("Saved.", "finale")
        self.assertFalse(self.paused())
        self.final("share")
        self.assertTrue(self.paused())
        self.run_js("window.refuse(new Error('refused'))")
        self.chrome.wait("!document.querySelector('#finale button').disabled", 5)
        self.assertIn("didn't work", self.status("finale"))
        self.assertFalse(self.paused())


if __name__ == "__main__":
    unittest.main()
