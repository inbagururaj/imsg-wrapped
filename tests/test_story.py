"""The story in a real browser, at 450 by 800, with synthetic data only.

Needs Google Chrome (or IMW_CHROME); skipped without it.
"""
import os
import pathlib
import tempfile
import time
import unittest
from datetime import timedelta

from imw import render, stats
from tests import browser
from tests.test_stats import START, Maker, named

LONG_NAME = "Maximiliana Featherstonehaugh-Worthington the Third"
PEOPLE = ("Pat", "Sam", LONG_NAME, "Robin", "Alex")


def full_result():
    """Stats that fill every card, with long names among them."""
    msg = Maker()
    handles = ["+155555500%02d" % i for i in range(len(PEOPLE))]
    emojis = "😂❤🔥👀🎉"
    words = ("volcano", "pineapple", "walrus", "lantern", "absolutely")
    messages = []
    for i, handle in enumerate(handles):
        for n in range(60 - 9 * i):
            messages.append(msg(
                START + timedelta(days=n % 40, minutes=n), handle=handle,
                me=n % 3 != 0, text="%s %s" % (words[i], emojis[i])))
    for group in range(5):
        for n in range(30 - 4 * group):
            messages.append(msg(
                START + timedelta(days=group, minutes=n), group=group + 1,
                me=n % 2 == 0, name="Synthetic Group %d" % (group + 1)))
    result = stats.compute_stats(messages, named(dict(zip(handles, PEOPLE))))
    result["awards"] = {
        "early_bird_duo": {"name": "Sam", "percent": 62.0, "score": 3.1,
                           "z": 5.0},
        "three_am_bestie": {"name": LONG_NAME, "percent": 48.0, "score": 4.2,
                            "z": 6.0},
    }
    result["timing_award"] = "three_am_bestie"
    result["reply"] = {
        "kind": "fanning", "name": "Robin", "unanswered": 18, "turns": 60,
        "percent": 30.0, "average": 12.0, "z": 4.29}
    result["top_words"] = [
        {"word": word, "count": 60 - 9 * i} for i, word in enumerate(words)]
    return result


@unittest.skipUnless(browser.available(), "Google Chrome is not installed")
class StoryCase(unittest.TestCase):
    make_result = staticmethod(full_result)

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.result = cls.make_result()
        cls.cards = render.card_ids(cls.result)
        path = os.path.join(temp.name, "story.html")
        render.write_html(path, 2025, cls.result)
        cls.url = pathlib.Path(path).as_uri()
        cls.chrome = browser.Browser()
        cls.addClassCleanup(cls.chrome.close)

    def open(self, start=True, sound=browser.FAKE_AUDIO, **options):
        """Load the story and, unless told not to, get past "Tap to start"."""
        self.chrome.open(self.url, script=sound, **options)
        if start:
            self.chrome.key("Enter")

    def tearDown(self):
        self.assertEqual(self.chrome.run("window.errors"), [])

    def run_js(self, expression):
        return self.chrome.run(expression)

    def tick(self, ms):
        self.run_js("window.tick(%d)" % ms)

    def card(self):
        return self.run_js("document.querySelector('.card.active').id")[5:]

    def fills(self):
        return self.run_js(
            "Array.from(document.querySelectorAll('.progress i'), function (i) {"
            " return new DOMMatrix(getComputedStyle(i).transform).a; })")

    def assert_bars(self, index, filled=0.0):
        expected = [1] * index + [filled] + [0] * (len(self.cards) - index - 1)
        actual = self.fills()
        self.assertEqual(len(actual), len(expected))
        for got, want in zip(actual, expected):
            self.assertAlmostEqual(got, want, delta=.005, msg=actual)

    def paused(self):
        return self.run_js(
            "document.getElementById('stage').classList.contains('paused')")

    def animations(self):
        return self.run_js(
            "document.getAnimations().map(function (a) { return a.playState; })")

    def replay_shown(self):
        return self.run_js(
            "document.getElementById('replay').getClientRects().length > 0")

    def hide(self, hidden):
        self.run_js(
            "Object.defineProperty(document, 'visibilityState', {"
            " configurable: true, get: function () { return '%s'; } });"
            " document.dispatchEvent(new Event('visibilitychange'))"
            % ("hidden" if hidden else "visible"))

    def tap(self, x, held=0):
        self.chrome.mouse("mousePressed", x, 400)
        self.tick(held)
        self.chrome.mouse("mouseReleased", x, 400)


class TimerTests(StoryCase):
    def test_the_intro_lasts_two_and_a_half_seconds(self):
        for reduced in (False, True):
            self.open(reduced=reduced)
            self.assert_bars(0)
            self.tick(1250)
            self.assert_bars(0, .5)
            self.tick(1200)
            self.assertEqual(self.card(), "intro")
            self.tick(100)
            self.assertEqual(self.card(), "total")
        self.chrome.key("ArrowLeft")
        self.tick(2400)
        self.assertEqual(self.card(), "intro")
        self.tick(200)
        self.assertEqual(self.card(), "total")

    def test_the_tap_does_not_replay_the_entrance(self):
        self.open(start=False, clock=False)
        age = ("document.querySelector('.card.active .blob')"
               ".getAnimations()[0].currentTime")
        time.sleep(1)
        self.chrome.key("Enter")
        self.assertGreater(self.run_js(age), 900)
        # What has already been seen is not sounded again.
        self.assertLess(self.run_js("window.story.audio().cues[0].at"), 0)
        self.chrome.key("ArrowLeft")
        self.assertLess(self.run_js(age), 500)

    def test_the_entrance_fits_the_intro(self):
        self.open()
        self.assertLess(self.run_js(
            "Math.max.apply(null, Array.from(document.querySelectorAll("
            "'#card-intro .content [style*=\"--d\"]'), function (n) {"
            " return parseFloat(n.style.getPropertyValue('--d')); }))"), 1.6)

    def test_each_card_lasts_ten_seconds_and_the_bar_follows(self):
        self.open()
        self.chrome.key("ArrowRight")
        self.assert_bars(1)
        self.tick(2500)
        self.assert_bars(1, .25)
        self.tick(5000)
        self.assert_bars(1, .75)
        self.tick(2400)
        self.assertEqual(self.card(), "total")
        self.tick(200)
        self.assertEqual(self.card(), "contacts")
        self.assert_bars(2, .01)

    def test_plays_to_the_last_card_then_offers_replay(self):
        self.open()
        for index, name in enumerate(self.cards):
            self.assertEqual(self.card(), name)
            self.assertFalse(self.replay_shown(), name)
            self.tick(2500 if index == 0 else
                      10000 if index < len(self.cards) - 1 else 9900)
        self.assertEqual(self.card(), "summary")
        self.tick(200)
        self.assertTrue(self.replay_shown())
        self.tick(60000)
        self.assertEqual(self.card(), "summary")
        self.assert_bars(len(self.cards) - 1, 1)
        box = self.run_js(
            "(function (r) { return [r.x + r.width / 2, r.y + r.height / 2]; })"
            "(document.getElementById('replay').getBoundingClientRect())")
        self.chrome.mouse("mousePressed", *box)
        self.chrome.mouse("mouseReleased", *box)
        self.assertEqual(self.card(), "intro")
        self.assertFalse(self.replay_shown())
        self.assert_bars(0)
        self.tick(2500)
        self.assertEqual(self.card(), "total")

    def test_skipping_past_the_last_card_ends_it(self):
        self.open()
        self.run_js("window.story.show(99)")
        self.chrome.key("ArrowRight")
        self.assertTrue(self.replay_shown())
        self.assert_bars(len(self.cards) - 1, 1)
        self.chrome.key("ArrowRight")
        self.assertEqual(self.card(), "summary")
        self.chrome.key("ArrowLeft")
        self.assertEqual(self.card(), self.cards[-2])
        self.assertFalse(self.replay_shown())
        self.assert_bars(len(self.cards) - 2)


class NavigationTests(StoryCase):
    def test_click_and_arrows_skip_and_go_back_with_fresh_bars(self):
        self.open()
        self.tick(1000)
        self.tap(400, held=50)
        self.assertEqual(self.card(), "total")
        self.assert_bars(1)
        self.tick(6000)
        self.chrome.key("ArrowRight")
        self.assertEqual(self.card(), "contacts")
        self.assert_bars(2)
        self.tick(3000)
        self.tap(40, held=50)
        self.assertEqual(self.card(), "total")
        self.assert_bars(1)
        self.chrome.key("ArrowLeft")
        self.assertEqual(self.card(), "intro")
        # The skipped time is forgotten: its full time again.
        self.tick(2400)
        self.assertEqual(self.card(), "intro")

    def test_back_on_the_first_card_starts_it_again(self):
        self.open()
        self.tick(7000)
        self.chrome.key("ArrowLeft")
        self.assertEqual(self.card(), "intro")
        self.assert_bars(0)

    def test_progress_bar_jumps(self):
        self.open()
        self.run_js("document.querySelectorAll('.progress button')[4].click()")
        self.assertEqual(self.card(), self.cards[4])
        self.assert_bars(4)

    def test_swipes(self):
        self.open()
        for start, end, expected in ((350, 100, "total"), (100, 350, "intro")):
            self.chrome.mouse("mousePressed", start, 400)
            self.chrome.mouse("mouseMoved", end, 405)
            self.chrome.mouse("mouseReleased", end, 405)
            self.assertEqual(self.card(), expected)
            self.assertFalse(self.paused())

    def test_transitions_move_both_cards_and_reverse(self):
        self.open()
        seen = []
        for key, expected in (("ArrowRight", "fwd"),) * 5 + (
                ("ArrowLeft", "back"),) * 5:
            self.chrome.key(key)
            incoming, outgoing, moving = self.run_js(
                "(function () {"
                " var a = document.querySelector('.card.enter'),"
                "     b = document.querySelector('.card.leaving');"
                " return [a.className, b.className, [a, b].every(function (c) {"
                "   return c.getAnimations().length > 0; })]; })()")
            self.assertTrue(moving, (incoming, outgoing))
            self.assertIn(expected, incoming.split())
            self.assertIn(expected, outgoing.split())
            seen.append(next(
                c for c in incoming.split() if c.startswith("t-")))
        self.assertEqual(len(set(seen[:5])), 5)
        self.assertEqual(seen[5:], seen[:5][::-1])
        # Left alone, a transition cleans up after itself.
        self.chrome.wait(
            "!document.querySelector('.leaving, .enter, .disc')", 5)

    def test_rapid_clicking(self):
        self.open()
        for _ in range(7):
            self.tap(400, held=10)
        for _ in range(3):
            self.tap(40, held=10)
        self.assertEqual(self.card(), self.cards[4])
        self.assert_bars(4)
        self.assertFalse(self.paused())
        counts = self.run_js(
            "['.card.active', '.card.leaving', '.disc', '.card.live'].map("
            "function (s) { return document.querySelectorAll(s).length; })")
        self.assertEqual(counts[0], 1)
        self.assertLessEqual(counts[1], 1)
        self.assertLessEqual(counts[2], 1)
        self.assertLessEqual(counts[3], 2)
        # Only one timer survives: one advance after ten seconds, not several.
        self.tick(10001)
        self.assertEqual(self.card(), self.cards[5])
        for _ in range(40):
            self.chrome.key("ArrowRight")
        for _ in range(40):
            self.chrome.key("ArrowLeft")
        self.assertEqual(self.card(), "intro")
        self.chrome.wait("!document.querySelector('.leaving, .disc')", 5)


class PauseTests(StoryCase):
    def assert_frozen(self):
        self.assertTrue(self.paused())
        states = self.animations()
        self.assertTrue(states)
        self.assertEqual(set(states) - {"paused", "finished"}, set())

    def assert_running(self):
        self.assertFalse(self.paused())
        self.assertIn("running", self.animations())

    def test_space_toggles_timer_and_animations(self):
        self.open()
        self.chrome.key("ArrowRight")  # a ten-second card
        self.tick(3000)
        self.chrome.key("Space")
        self.assert_frozen()
        self.chrome.key("Space", repeat=True)
        self.tick(60000)
        self.assertEqual(self.card(), "total")
        self.assert_bars(1, .3)
        self.chrome.key("Space")
        self.assert_running()
        self.tick(6900)
        self.assertEqual(self.card(), "total")
        self.tick(200)
        self.assertEqual(self.card(), "contacts")

    def test_moving_on_ends_a_space_pause(self):
        self.open()
        self.chrome.key("Space")
        self.chrome.key("ArrowRight")
        self.assert_running()

    def test_holding_pauses_and_releasing_does_not_skip(self):
        self.open()
        self.chrome.key("ArrowRight")  # a ten-second card
        self.tick(2000)
        for x, held in ((400, 250), (40, 250), (400, 8000)):
            self.chrome.mouse("mousePressed", x, 400)
            self.assert_frozen()
            self.tick(held)
            self.assert_bars(1, .2)
            self.chrome.mouse("mouseReleased", x, 400)
            self.assertEqual(self.card(), "total")
            self.assert_running()
        self.tick(8100)
        self.assertEqual(self.card(), "contacts")

    def test_a_lost_press_is_released(self):
        self.open()
        for event in ("blur", "pointercancel"):
            self.chrome.mouse("mousePressed", 400, 400)
            self.run_js("window.dispatchEvent(new Event('%s'))" % event)
            # pointercancel without a matching id is still a cancel.
            self.assertFalse(self.paused(), event)
            self.chrome.mouse("mouseReleased", 400, 400)
            self.assertEqual(self.card(), "intro")

    def test_hidden_window(self):
        self.open()
        self.chrome.key("ArrowRight")  # a ten-second card
        self.tick(4000)
        self.hide(True)
        self.assert_frozen()
        self.tick(120000)
        self.assertEqual(self.card(), "total")
        self.assert_bars(1, .4)
        self.hide(False)
        self.assert_running()
        self.tick(6100)
        self.assertEqual(self.card(), "contacts")

    def test_showing_the_window_keeps_a_space_pause(self):
        self.open()
        self.chrome.key("Space")
        self.hide(True)
        self.hide(False)
        self.assertTrue(self.paused())

    def test_counting_waits_while_paused(self):
        self.open()
        self.run_js("window.story.show(1)")
        text = "document.querySelector('#card-total .huge').textContent"
        final = "{:,}".format(self.result["totals"]["total"])
        self.tick(1500)
        self.chrome.key("Space")
        middle = self.run_js(text)
        self.assertNotEqual(middle, final)
        self.tick(20000)
        self.assertEqual(self.run_js(text), middle)
        self.chrome.key("Space")
        self.tick(5000)
        self.assertEqual(self.run_js(text), final)


class RealTimeTests(StoryCase):
    def test_the_real_clock_fills_the_bar(self):
        self.open(clock=False)
        began = time.monotonic()
        first = self.fills()[0]
        time.sleep(1.5)
        second = self.fills()[0]
        passed = time.monotonic() - began
        self.assertAlmostEqual(second - first, passed / 2.5, delta=.08)

    def test_animations_really_stop(self):
        self.open(clock=False)
        times = ("document.getAnimations().map("
                 "function (a) { return a.currentTime; })")
        self.chrome.key("Space")
        time.sleep(.2)
        before, bar = self.run_js(times), self.fills()[0]
        time.sleep(.5)
        self.assertEqual(self.run_js(times), before)
        self.assertEqual(self.fills()[0], bar)

    def test_still_moving_late_in_a_card(self):
        self.open(clock=False)
        for index, name in enumerate(self.cards):
            self.run_js("window.story.show(%d)" % index)
            loops = self.run_js(
                "document.querySelector('#card-%s').getAnimations("
                "{subtree: true}).filter(function (a) {"
                " return a.effect.getTiming().iterations === Infinity;"
                " }).length" % name)
            self.assertGreater(loops, 10, name)

    def test_floating_emojis_never_reach_the_text(self):
        self.open(clock=False)
        for index, name in enumerate(self.cards):
            near = self.run_js("""(function () {
              window.story.show(%d);
              window.story.settle();
              var card = document.querySelector('.card.active');
              var text = card.querySelector('.content').getBoundingClientRect();
              window.story.show(%d);
              var found = [];
              [0, 400, 900, 1700, 2600, 4100, 6300, 9900].forEach(function (time) {
                document.getAnimations().forEach(function (a) {
                  a.pause();
                  a.currentTime = time;
                });
                card.querySelectorAll('.floaty').forEach(function (node) {
                  var box = node.getBoundingClientRect();
                  var across = Math.min(box.right, text.right) - Math.max(box.left, text.left);
                  var down = Math.min(box.bottom, text.bottom) - Math.max(box.top, text.top);
                  // A few pixels of a turned emoji's empty corner are fine.
                  if (across > 5 && down > 5) {
                    found.push([node.style.left, node.style.top, time, across, down]);
                  }
                });
              });
              return found;
            })()""" % (index, index))
            self.assertEqual(near, [], name)

    def test_only_transforms_and_opacity_move(self):
        self.open(clock=False)
        used = set()
        for index in range(len(self.cards)):
            self.run_js("window.story.show(%d)" % index)
            used.update(self.run_js(
                "[].concat.apply([], document.getAnimations().map(function (a) {"
                " return [].concat.apply([], a.effect.getKeyframes().map("
                "   function (k) { return Object.keys(k); })); }))"))
        self.assertEqual(
            used - {"offset", "computedOffset", "easing", "composite"},
            {"transform", "opacity"})


class FinishedPictureTests(StoryCase):
    def test_settle(self):
        self.open()
        for index, name in enumerate(self.cards):
            self.run_js("window.story.show(%d); window.tick(700);"
                        " window.story.settle()" % index)
            self.assertEqual(self.card(), name)
            self.assertEqual(self.animations(), [], name)
            self.assertFalse(self.run_js(
                "!!document.querySelector('.leaving, .enter, .disc')"))
            self.assertFalse(self.replay_shown())
            self.assert_layout(name)
            self.tick(30000)
            self.assertEqual(self.card(), name)
        total = self.run_js(
            "window.story.show(1); window.story.settle();"
            " document.querySelector('#card-total .huge').textContent")
        self.assertEqual(total, "{:,}".format(self.result["totals"]["total"]))
        self.chrome.key("Space")  # starts the settled card again
        self.assertFalse(self.paused())
        self.assert_bars(1)

    def assert_layout(self, name):
        """Text is inside the card, clear of the bars and the replay button,
        and above all decoration."""
        problems = self.run_js("""(function () {
          var card = document.querySelector('.card.active');
          var frame = card.getBoundingClientRect();
          var top = document.getElementById('progress').getBoundingClientRect().bottom;
          var replay = document.getElementById('replay');
          var bottom = frame.bottom;
          if (card.classList.contains('last')) {
            document.getElementById('stage').classList.remove('settled');
            replay.hidden = false;
            bottom = replay.getBoundingClientRect().top;
            replay.hidden = true;
            document.getElementById('stage').classList.add('settled');
          }
          var box = card.querySelector('.content').getBoundingClientRect();
          var found = [];
          if (box.top < top || box.bottom > bottom) { found.push('outside ' + box.top + ' ' + box.bottom); }
          if (box.left < frame.left || box.right > frame.right) { found.push('too wide'); }
          if (getComputedStyle(card.querySelector('.decor')).zIndex !== '-1') { found.push('decor in front'); }
          return found;
        })()""")
        self.assertEqual(problems, [], name)
        self.assertEqual(self.run_js("[innerWidth, innerHeight]"), [450, 800])


class ReducedMotionTests(StoryCase):
    def test_nothing_moves_but_the_story_still_plays(self):
        self.open(reduced=True)
        for index, name in enumerate(self.cards):
            self.assertEqual(self.card(), name)
            self.assertEqual(self.animations(), [], name)
            self.assertFalse(self.run_js(
                "!!document.querySelector('.leaving, .enter, .disc')"))
            self.assert_bars(index)
            half = 1250 if name == "intro" else 5000
            self.tick(half)
            self.assert_bars(index, .5)
            self.tick(half)
        self.assertTrue(self.replay_shown())

    def test_numbers_do_not_count(self):
        self.open(reduced=True)
        self.chrome.key("ArrowRight")
        self.assertEqual(
            self.run_js("document.querySelector('#card-total .huge').textContent"),
            "{:,}".format(self.result["totals"]["total"]))

    def test_pausing(self):
        self.open(reduced=True)
        self.chrome.key("Space")
        self.tick(30000)
        self.assertEqual(self.card(), "intro")
        self.chrome.key("Space")
        self.tick(2500)
        self.assertEqual(self.card(), "total")


class HeadlineTests(StoryCase):
    def test_words_keep_the_text(self):
        self.open()
        copies = self.run_js(
            "Array.from(document.querySelectorAll('.title:not(.teaser)'),"
            " function (t) {"
            " return [t.textContent, t.querySelectorAll('.word').length]; })")
        data = self.run_js(
            "(function (d) { return d.cards.map(function (id) {"
            " return d.copy[id].headline; }); })"
            "(JSON.parse(document.getElementById('data').textContent))")
        self.assertEqual([text for text, _ in copies], data)
        self.assertEqual([count for _, count in copies],
                         [len(text.split()) for text in data])
        teasers = self.run_js(
            "Array.from(document.querySelectorAll('.card'), function (c) {"
            " var t = c.querySelector('.teaser');"
            " return [c.id.slice(5), t && t.textContent]; })")
        self.assertEqual(
            {card: text for card, text in teasers if text},
            {card: copy["teaser"] for card, copy in self.run_js(
                "JSON.parse(document.getElementById('data').textContent).copy"
            ).items() if "teaser" in copy})


if __name__ == "__main__":
    unittest.main()
