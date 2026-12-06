""""Hide names", which changes the story as it plays. Synthetic data only.

Needs Google Chrome (or IMW_CHROME); skipped without it.
"""
import time
import unittest
from datetime import timedelta

from imw import stats
from tests.test_reveal import SEEN
from tests.test_share import ShareCase
from tests.test_stats import START, Maker, named
from tests.test_story import LONG_NAME

HANDLES = ("+15555550101", "+15555550102", "+15555550103", "+15555550177",
           "vexley@example.com")
SAVED = ("Zeldrina", "Quorvath", LONG_NAME)  # the others are unsaved
WORDS = ("volcano", "pineapple", "walrus", "lantern", "absolutely")
# Every contact, group, number, email and signature word of private_result(),
# and the placeholders there used to be. None may show while names are hidden.
NAMES = ("zeldrina", "quorvath", "maximiliana", "featherstone", "worthington",
         "kraken", "mothball", "5555550", "vexley", "example.com") + WORDS
SECRETS = NAMES + ("synthetic", "@", "friend a", "group a", "•")
# The cards that say something else while names are hidden, and the one that
# is left out.
NAMING = ("contacts", "groups", "three_am", "reply", "initiator", "summary")
SKIPPED = "words"
SUSPENSE = ("contacts", "groups", "emojis", "style", "three_am", "reply",
            "initiator", "busiest_day")
BOX = "#finale .hide input"

PROBES = """
// Every text and attribute in the page, seen or not.
window.everything = function () {
  var found = [document.title, document.getElementById('stage').textContent];
  document.body.querySelectorAll('*:not(script)').forEach(function (node) {
    Array.from(node.attributes).forEach(function (a) { found.push(a.value); });
  });
  return found.join(' | ');
};
// The texts of the finished card on screen that a picture of it should have.
window.screenTexts = function () {
  var walker = document.createTreeWalker(
    document.querySelector('.card.active .content'), NodeFilter.SHOW_TEXT);
  var found = [];
  while (walker.nextNode()) {
    var node = walker.currentNode;
    if (!node.parentElement.closest('.teaser, .hint, .brand, .burst') &&
        node.textContent.trim()) {
      found.push(node.textContent);
    }
  }
  return found;
};
window.opacity = function (selector) {
  var product = 1;
  for (var node = document.querySelector(selector); node; node = node.parentElement) {
    product *= Number(getComputedStyle(node).opacity);
  }
  return product;
};
window.animationsOfCard = function () {
  return document.querySelector('.card.active').getAnimations({ subtree: true });
};
"""

WINNER = ".card.active .secret, .card.active .row.first"


def private_result():
    """Stats that fill every card and name people in every way there is."""
    msg = Maker()
    messages = []
    for i, handle in enumerate(HANDLES):
        for n in range(60 - 9 * i):
            messages.append(msg(
                START + timedelta(days=n % 40, minutes=n), handle=handle,
                me=n % 3 != 0, text="%s %s" % (WORDS[i], "😂❤🔥👀🎉"[i])))
    groups = (("Synthetic Krakens", ()), (None, HANDLES),
              ("Mothball Society", ()))
    for group, (name, members) in enumerate(groups, 1):
        for n in range(34 - 4 * group):
            messages.append(msg(
                START + timedelta(days=group, minutes=n), group=group,
                me=n % 5 < 2, name=name, members=members))
    result = stats.compute_stats(
        messages, named(dict(zip(HANDLES, SAVED))))
    result["awards"] = {"early_bird_duo": None, "three_am_bestie": {
        "name": "Quorvath", "percent": 48.0, "score": 4.2, "z": 6.0}}
    result["timing_award"] = "three_am_bestie"
    result["reply"] = {
        "kind": "fanning", "name": HANDLES[3], "unanswered": 18, "turns": 60,
        "percent": 30.0, "average": 12.0, "z": 4.29}
    return result


def whole(value):
    return "%d%%" % int(value + .5)


def short_decimal(value):
    text = "%.1f" % value
    return text[:-2] if text.endswith(".0") else text


def squeezed(texts):
    return "".join("".join(texts).split()).upper()


class HideCase(ShareCase):
    make_result = staticmethod(private_result)

    def open(self, **options):
        super().open(**options)
        self.run_js(SEEN + PROBES + "true")

    def length(self, name):
        return 2500 if name == "intro" else 10000

    def finish(self, name):
        """Show a card and let its entrance and counting end."""
        self.go(name)
        self.tick(self.length(name) - 500)

    def kept(self):
        """The cards of the story while names are hidden."""
        return [name for name in self.cards if name != SKIPPED]

    def toggle(self):
        """Click "Hide names", on the last card."""
        self.press(BOX)

    def switch(self, hidden):
        """Hide or show names on the last card, from wherever the story is."""
        self.go(self.cards[-1])
        if self.names_hidden() != hidden:
            self.run_js("document.querySelector('%s').click()" % BOX)
        self.assertEqual(self.names_hidden(), hidden)

    def names_hidden(self):
        hidden = self.run_js("document.querySelector('%s').checked" % BOX)
        note = self.run_js("!document.querySelector('.names-note').hidden")
        self.assertEqual(note, hidden)
        return hidden

    def bars(self):
        """(the labels of the progress bars shown, their fills)."""
        return self.run_js(
            "(function (b) { return [b.map(function (n) {"
            " return n.getAttribute('aria-label'); }), b.map(function (n) {"
            " return new DOMMatrix(getComputedStyle(n.firstChild).transform).a;"
            " })]; })(Array.from(document.querySelectorAll("
            "'.progress button')).filter(function (n) {"
            " return n.getClientRects().length; }))")

    def assert_hidden_bars(self, name, filled=0.0):
        labels, fills = self.bars()
        cards = self.kept()
        self.assertEqual(labels, ["Card %d of %d" % (i + 1, len(cards))
                                  for i in range(len(cards))])
        index = cards.index(name)
        expected = [1] * index + [filled] + [0] * (len(cards) - index - 1)
        for got, want in zip(fills, expected):
            self.assertAlmostEqual(got, want, delta=.005, msg=fills)

    def screen(self):
        return self.run_js("window.screenTexts()")

    def picture(self, name):
        """(the PNG as shown now, the strings drawn on it)."""
        return self.run_js(
            "window.drawn = []; [window.story.image(%d), window.drawn]"
            % self.cards.index(name))

    def assert_clean(self, text, where=None):
        if not isinstance(text, str):
            text = " ".join(text)
        found = [s for s in SECRETS if s.lower() in text.lower()]
        self.assertEqual(found, [], where)

    def assert_picture_matches_screen(self, name):
        screen = self.screen()
        drawn = self.picture(name)[1]
        self.assertEqual(drawn[-1], "IMESSAGE WRAPPED 2025")
        for text in screen:
            if LONG_NAME not in text:  # which a narrow row may cut short
                self.assertIn(squeezed([text]), squeezed(drawn), name)
        for line in drawn[:-1]:
            if not line.endswith("…"):
                self.assertIn(squeezed([line]), squeezed(screen), name)

    def opacity(self, selector):
        return self.run_js("window.opacity('%s')" % selector)

    def restart(self, name):
        """Show a card with no transition, from its beginning."""
        self.go(name)
        self.go(name)

    def freeze_at(self, ms):
        """Pause the story with the card's entrance ms along."""
        self.chrome.key("Space")
        self.run_js("window.animationsOfCard().forEach("
                    "function (a) { a.currentTime = %d; })" % ms)

    def ages(self):
        return self.run_js("window.animationsOfCard().map("
                           "function (a) { return a.currentTime; })")

    def assert_ages(self, ms):
        ages = self.ages()
        self.assertGreater(len(ages), 10)
        for age in ages:
            self.assertAlmostEqual(age, ms, delta=1)

    def cue(self, kind):
        found, = [c for c in self.audio()["cues"] if c["kind"] == kind]
        return found


class ToggleTests(HideCase):
    def test_every_card_changes_on_screen_and_in_its_picture(self):
        self.open()
        shown = {}
        for name in self.cards:
            self.finish(name)
            shown[name] = (self.screen(),) + tuple(self.picture(name))
            self.assert_picture_matches_screen(name)
        self.switch(True)
        for name in self.kept():
            with self.subTest(name):
                self.finish(name)
                hidden = self.screen()
                self.assert_clean(hidden, name)
                self.assert_clean(self.picture(name)[1], name)
                self.assert_picture_matches_screen(name)
                if name in NAMING:
                    self.assertNotEqual(hidden, shown[name][0])
                    self.assertNotEqual(self.picture(name)[1], shown[name][2])
                else:
                    self.assertEqual(hidden, shown[name][0])
        self.assertIsNone(self.run_js(
            "window.story.image(%d)" % self.cards.index(SKIPPED)))
        self.switch(False)
        for name in self.cards:
            with self.subTest(name):
                self.finish(name)
                # The same words drawn; the bytes of two drawings may differ.
                self.assertEqual(
                    (self.screen(), self.picture(name)[1]),
                    (shown[name][0], shown[name][2]))

    def test_one_checkbox_on_the_last_card_only(self):
        self.open()
        self.assertEqual(self.run_js(
            "Array.from(document.querySelectorAll('input'),"
            " function (i) { return i.closest('[id]').id; })"), ["finale"])
        self.assertNotIn("\U0001f648", self.run_js("window.everything()"))
        self.assertEqual(self.run_js(
            "document.querySelector('#finale .hide').textContent"),
            "Hide names")
        for name in self.cards:
            self.go(name)
            self.assertEqual(self.shown(BOX), name == self.cards[-1], name)
        self.assertFalse(self.shown(".names-note"))
        self.toggle()
        self.assertTrue(self.shown(".names-note"))
        self.assertEqual(self.run_js(
            "document.querySelector('.names-note').textContent"),
            "Names hidden")

    def test_nothing_private_is_anywhere_while_hidden(self):
        self.open()
        shown = self.run_js("window.everything()").lower()
        for secret in NAMES:
            self.assertIn(secret, shown)
        self.switch(True)
        self.assert_clean(self.run_js("window.everything()"))
        for name in self.kept():
            with self.subTest(name):
                self.go(name)
                self.tick(1000)
                self.assert_clean(self.run_js("window.everything()"))
                self.tick(self.length(name) - 1500)
                self.assert_clean(self.run_js("window.everything()"))
                # Through the buttons, as a person would.
                last = name == self.cards[-1]
                self.run_js("window.drawn = []")
                if last:
                    self.final("share")
                else:
                    self.press("#share")
                    self.menu("share")
                self.assert_clean(self.run_js("window.drawn"), name)
                self.assertTrue(self.run_js("window.drawn.length"))
                file = self.run_js(
                    "window.shared[window.shared.length - 1].files[0].name")
                self.assertEqual(file, "imessage-wrapped-2025-%s.png" % name)
                self.assert_clean(file)
                self.run_js("window.endShare()")
                self.wait_status("Shared.", "finale" if last else "menu")
                self.assert_clean(self.run_js("window.everything()"))
                if not last:
                    self.press("#menu .close")

    def test_the_numbers_that_replace_the_names(self):
        self.open()
        self.switch(True)
        result = self.result
        top, group = result["top_contacts"][0], result["top_groups"][0]
        spread, groups = result["concentration"], result["group_overview"]
        how, start = result["writing"], result["initiator"]
        day = result["busiest_day"]
        hour = how["active_hour"]
        expected = {
            "contacts": [
                whole(spread["top1_percent"]), whole(spread["top5_percent"]),
                str(spread["people_texted"]), str(top["sent"]),
                str(top["received"])],
            "groups": [
                whole(groups["percent"]), str(groups["active"]),
                str(group["total"]), whole(groups["top_my_percent"])],
            "style": [
                short_decimal(how["words_per_message"]),
                whole(how["emoji_percent"]),
                "%d %s" % (hour % 12 or 12, "AM" if hour < 12 else "PM")],
            "three_am": [
                "48%", "That is 4.2× the share across all your 1-on-1 chats."],
            "reply": ["30%", "12%"],
            "initiator": [
                whole(start["my_percent"]), str(start["started_by_me"]),
                str(start["conversations"])],
            "summary": [
                str(result["totals"]["total"]), str(result["totals"]["sent"]),
                str(result["totals"]["received"]), str(top["total"]),
                str(group["total"]), short_decimal(result["daily_average"]),
                result["top_emojis"][0]["emoji"],
                "Mar %d · %d messages" % (int(day["date"][-2:]), day["count"]),
                whole(start["my_percent"])],
        }
        self.assertEqual(sorted(expected), sorted(NAMING + ("style",)))
        for name, values in expected.items():
            drawn = self.picture(name)[1]
            text = " ".join(drawn)
            for value in values:
                self.assertIn(value, text if " " in value else drawn, name)

    def test_the_label_is_on_each_picture_once(self):
        self.open()
        for name in self.cards:
            for hide in (False, True):
                if hide and name == SKIPPED:
                    continue
                drawn = self.image(name, hide)[1]
                self.assertEqual(
                    " ".join(drawn).upper().count("IMESSAGE"), 1, (name, hide))
                self.assertEqual(drawn.count("IMESSAGE WRAPPED 2025"), 1)
        # On screen the headings stay.
        for name in ("intro", "summary"):
            self.assertIn("iMessage Wrapped", self.run_js(
                "document.querySelector('#card-%s .brand').textContent" % name))

    def test_the_skipped_card_in_bars_navigation_and_music(self):
        self.open()
        before = self.cards[self.cards.index(SKIPPED) - 1]
        self.assertEqual(len(self.bars()[0]), len(self.cards))
        self.switch(True)
        self.assert_hidden_bars("summary")
        ways = (
            (lambda: self.chrome.key("ArrowRight"),
             lambda: self.chrome.key("ArrowLeft")),
            (lambda: self.tap(400, held=50), lambda: self.tap(40, held=50)),
            (lambda: self.tick(10001),
             lambda: self.press(".progress button:nth-child(%d)"
                                % (self.cards.index(before) + 1))),
        )
        for forward, back in ways:
            self.go(before)
            forward()
            self.assertEqual(self.card(), "style")
            self.tick(1000)
            self.assert_hidden_bars("style", .1)
            self.assert_playing("style")
            back()
            self.assertEqual(self.card(), before)
            self.assert_hidden_bars(before)
        self.go(SKIPPED)  # asked for outright, the next card shows instead
        self.assertEqual(self.card(), "style")
        self.switch(False)
        labels = self.bars()[0]
        self.assertEqual(len(labels), len(self.cards))
        self.assertEqual(labels[-1], "Card %d of %d" % ((len(self.cards),) * 2))
        self.assert_bars(len(self.cards) - 1)
        self.go(before)
        self.chrome.key("ArrowRight")
        self.assertEqual(self.card(), SKIPPED)
        self.assert_playing(SKIPPED)
        self.chrome.key("ArrowRight")
        self.assertEqual(self.card(), "style")

    def test_toggling_keeps_the_last_card_and_its_time(self):
        self.open()
        self.go("summary")
        self.tick(1000)
        winding = self.run_js("probe.windings().length")
        for hidden in (True, False, True):
            self.toggle()
            self.assertEqual(self.names_hidden(), hidden)
            self.assertEqual(self.card(), "summary")
            self.assertAlmostEqual(self.bars()[1][-1], .1, delta=.005)
            self.assertFalse(self.paused())
            self.assert_playing("summary")
            self.assertEqual(self.run_js("probe.windings().length"), winding)
        self.tick(9100)
        self.assertTrue(self.replay_shown())

    def test_off_on_load_and_after_replay(self):
        self.open()
        self.assertFalse(self.names_hidden())
        self.switch(True)
        self.tick(10100)
        for hidden in (False, True):
            self.toggle()
            self.assertEqual(self.names_hidden(), hidden)
            self.assertTrue(self.replay_shown())
            self.assertIsNone(self.audio()["playing"])
        self.press("#replay")
        self.assertEqual(self.card(), "intro")
        self.assertFalse(self.names_hidden())
        self.assertEqual(len(self.bars()[0]), len(self.cards))
        self.assertIn("Zeldrina", self.run_js("window.everything()"))
        self.switch(True)
        self.run_js("window.old = true")
        self.chrome.send("Page.reload")
        self.chrome.wait("!window.old && !!window.story &&"
                         " document.readyState === 'complete'")
        self.run_js(SEEN + PROBES + "true")
        self.assertFalse(self.names_hidden())

    def test_the_checkbox_by_keyboard(self):
        self.open()
        self.go("summary")
        self.run_js("document.querySelector('%s').focus()" % BOX)
        for hidden in (True, False):
            self.chrome.key("Space")
            self.assertEqual(self.names_hidden(), hidden)
            self.assertEqual(self.card(), "summary")
            self.assertFalse(self.paused())


class HiddenRevealTests(HideCase):
    def test_hidden_cards_keep_their_suspense(self):
        self.open()
        self.switch(True)
        for name in SUSPENSE:
            with self.subTest(name):
                self.restart(name)
                slam = self.cue("slam")["at"]
                self.assertEqual(self.cue("build")["until"], slam)
                hit = int(1000 * slam)
                answer = self.run_js(
                    "(function (c) { return c.querySelector('.verdict')"
                    ".textContent; })(document.querySelector('.card.active'))")
                teaser = self.run_js(
                    "!!document.querySelector('.card.active .teaser')")
                for moment in list(range(0, hit - 340, 400)) + [hit - 340]:
                    self.run_js("window.hold(%d)" % moment)
                    self.assertLess(self.opacity(WINNER), .01, moment)
                    self.assertNotIn(answer, self.run_js("window.seen()"))
                if teaser:
                    self.assertEqual(self.opacity(".card.active .teaser"), 1)
                self.run_js("window.hold(9000)")
                self.assertGreater(self.opacity(WINNER), .99)
                self.assertIn(answer, self.run_js("window.seen()"))
                if teaser:
                    self.assertEqual(self.opacity(".card.active .teaser"), 0)

    def test_hidden_cards_are_heard_and_read_in_time(self):
        self.open()
        self.switch(True)
        for name in self.kept():
            began = self.play(name)
            cues = self.audio()["cues"]
            latest = self.run_js(
                "Math.max(0, ...Array.from(document.querySelectorAll("
                "'.card.active .content .in, .card.active .content .word'),"
                " function (n) { return parseFloat("
                "n.style.getPropertyValue('--d')) || 0; }))")
            self.assertLess(latest + .85, 7, name)
            self.tick(self.length(name) - 10)
            heard = self.starts(began)
            for cue in cues:
                self.assertLess(cue["at"] * 1000, self.length(name), name)
                self.assertTrue(
                    any(abs(t - cue["at"]) < .003 for t in heard), (name, cue))

    def test_toggling_mid_entrance(self):
        self.open()
        self.restart("summary")
        self.freeze_at(1500)
        bar = self.bars()[1][-1]
        for hidden in (True, False, True):
            self.toggle()
            self.assertEqual(self.names_hidden(), hidden)
            self.assertTrue(self.paused())
            self.assert_ages(1500)
            self.assertAlmostEqual(self.bars()[1][-1], bar, delta=.005)

    def test_the_music_marks_the_new_card_in_step(self):
        self.open()
        self.restart("summary")
        self.tick(1000)
        self.toggle()
        self.assert_playing("summary")
        resumed = self.run_js("probe.now()")
        later = [c["at"] - 1.0 for c in self.audio()["cues"] if c["at"] > 1.01]
        self.assertTrue(later)
        self.tick(8900)
        heard = self.starts(resumed)
        for at in later:
            self.assertTrue(any(abs(t - at) < .003 for t in heard), at)

    def test_toggling_during_a_transition(self):
        self.open()
        self.go(self.cards[-2])
        self.chrome.key("ArrowRight")
        self.toggle()
        self.assertEqual(self.card(), "summary")
        self.assertFalse(self.run_js(
            "!!document.querySelector('.enter, .leaving, .disc')"))
        self.assertEqual(self.run_js(
            "document.querySelectorAll('.card.live').length"), 1)
        self.assertFalse(self.paused())

    def test_rapid_toggling(self):
        self.open()
        self.restart("summary")
        self.tick(2000)
        for _ in range(15):
            self.toggle()
        self.assertTrue(self.names_hidden())
        self.assert_clean(self.run_js("window.everything()"))
        self.run_js("for (var i = 0; i < 101; i++) {"
                    " document.querySelector('%s').click(); }" % BOX)
        self.assertFalse(self.names_hidden())
        self.assert_bars(len(self.cards) - 1, .2)
        self.assertFalse(self.paused())
        self.assert_playing("summary")
        self.tick(500)  # what each change cut off has had time to fade
        self.assertLess(self.audio()["voices"], 80)
        for part in (".card", ".card > .sheet > .content",
                     ".card > .sheet > .decor", ".progress button"):
            self.assertEqual(self.run_js(
                "document.querySelectorAll('%s').length" % part),
                len(self.cards), part)
        self.chrome.key("ArrowRight")
        self.tick(30000)
        self.assert_silent()

    def test_reduced_motion_changes_straight_to_the_end(self):
        self.open(reduced=True)
        self.go("summary")
        self.toggle()
        self.assertEqual(self.ages(), [])
        self.assertIn(str(self.result["totals"]["received"]), self.screen())
        self.assert_clean(self.run_js("window.seen()"))
        self.go("contacts")
        self.assertEqual(self.opacity(WINNER), 1)


def sparse_result():
    """A year with no 1-on-1 chats to rank, and one chat that slowed down."""
    msg = Maker()
    result = stats.compute_stats(
        [msg(group=1, name="Mothball Society", me=i % 2 == 0)
         for i in range(8)], named({}))
    result["reply"] = {"kind": "reach_out", "name": "Quorvath",
                       "earlier": 90, "later": 1}
    return result


class SparseTests(HideCase):
    make_result = staticmethod(sparse_result)

    def test_every_card_still_has_something_to_say(self):
        self.assertEqual(self.cards, [
            "intro", "total", "groups", "reply", "busiest_day", "summary"])
        self.open()
        self.switch(True)
        for index, name in enumerate(self.cards):
            self.go(name)
            self.tick(1000)
            self.assertEqual(self.card(), name)
            self.assert_bars(index, 1000 / self.length(name))
            self.assert_clean(self.run_js("window.everything()"), name)
        reply = " ".join(self.picture("reply")[1])
        self.assertIn("1 message in the second half", reply)
        self.assertIn("FIRST HALF 90", reply)
        summary = " ".join(self.picture("summary")[1])
        self.assertNotIn("#1 CHAT", summary)
        self.assertNotIn("TEXTED FIRST", summary)
        self.assertIn("IN YOUR TOP GROUP", summary)


class EmptyYearTests(HideCase):
    make_result = staticmethod(lambda: stats.compute_stats([]))

    def test_the_only_card_there_is(self):
        self.open()
        self.toggle()
        self.assertTrue(self.names_hidden())
        self.assertEqual(self.card(), "intro")
        self.assertIn("A quiet year.", " ".join(self.picture("intro")[1]))


if __name__ == "__main__":
    unittest.main()
