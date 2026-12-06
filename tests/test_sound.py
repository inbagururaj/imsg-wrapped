"""The story's soundtrack and its controls, in a real browser, on synthetic data.

Most tests replace Web Audio with a stand-in that records every node, driven by
the fake clock. The last two classes use Chrome's own Web Audio, muted at the
browser or rendered into memory, so nothing is ever heard.

Needs Google Chrome (or IMW_CHROME); skipped without it.
"""
import os
import time
import unittest

from tests import browser
from tests.test_story import StoryCase

# What the stand-in has been told, summed up in the page.
HELPERS = """
window.probe = {
  now: function () { var c = audioLog.contexts[0]; return c ? c.currentTime : 0; },
  // sounding or waiting, and not about to be cut off
  live: function () {
    return audioLog.sources.filter(function (s) {
      return !s.ended && s.stopAt > probe.now() + .06;
    }).length;
  },
  unended: function () {
    return audioLog.sources.filter(function (s) { return !s.ended; }).length;
  },
  plugged: function () {
    return audioLog.nodes.filter(function (n) { return n.outputs.length; }).length;
  },
  volume: function () {
    var out = audioLog.contexts[0].destination;
    return audioLog.nodes.filter(function (n) {
      return n.outputs.indexOf(out) >= 0;
    })[0].gain.last();
  },
  pitch: function (s) { return s.frequency ? s.frequency.events[0][1] : 0; },
  // the tape sound: 1 for each forward sweep made since "from", -1 for back
  windings: function (from) {
    return audioLog.sources.slice(from || 0).filter(function (s) {
      var events = s.frequency ? s.frequency.events : [];
      return events.length === 2 && Math.max(events[0][1], events[1][1]) === 2100 &&
        Math.min(events[0][1], events[1][1]) === 240;
    }).map(function (s) {
      return s.frequency.events[1][1] > s.frequency.events[0][1] ? 1 : -1;
    });
  }
};
"""

# The master chain: into the limiter, into the volume, into the speakers.
MASTER_NODES = 3


class SoundCase(StoryCase):
    def open(self, helpers=True, **options):
        super().open(**options)
        if helpers:
            self.run_js(HELPERS + "true")

    def audio(self):
        return self.run_js("window.story.audio()")

    def index(self, name):
        return self.cards.index(name)

    def play(self, name):
        """Start a card now, without the tape sound; returns the audio time."""
        return self.run_js("window.story.show(%d); probe.now()"
                           % self.index(name))

    def count(self):
        return self.run_js("audioLog.sources.length")

    def press(self, selector):
        x, y = self.run_js(
            "(function (r) { return [r.x + r.width / 2, r.y + r.height / 2]; })"
            "(document.querySelector('%s').getBoundingClientRect())" % selector)
        self.chrome.mouse("mousePressed", x, y)
        self.chrome.mouse("mouseReleased", x, y)

    def shown(self, selector):
        return self.run_js(
            "document.querySelector('%s').getClientRects().length > 0" % selector)

    def assert_silent(self):
        self.assertEqual(self.run_js("probe.live()"), 0)
        self.assertIsNone(self.audio()["playing"])
        before = self.count()
        self.tick(30000)
        self.assertEqual(self.count(), before)
        self.assertEqual(self.run_js("probe.unended()"), 0)
        self.assertEqual(self.audio()["voices"], 0)
        self.assertEqual(self.run_js("probe.plugged()"), MASTER_NODES)

    def assert_playing(self, name):
        state = self.audio()
        self.assertEqual(
            (state["playing"], state["context"], state["failure"]),
            (name, "running", None))
        self.assertGreater(state["voices"], 0)
        self.assertGreater(self.run_js("probe.live()"), 0)

    def starts(self, since, test="true"):
        """When sources passing test start, in seconds after since."""
        return self.run_js(
            "audioLog.sources.filter(function (s) { return s.startAt >= %r - .001"
            " && (%s); }).map(function (s) { return s.startAt - %r; })"
            % (since, test, since))


class StartGateTests(SoundCase):
    def test_nothing_starts_until_tapped(self):
        self.open(start=False)
        self.assertTrue(self.shown("#start"))
        self.assertIn("Tap to start", self.run_js(
            "document.getElementById('start').textContent"))
        self.tick(60000)
        self.assertEqual(self.card(), "intro")
        self.assert_bars(0)
        self.assertFalse(self.paused())  # the card still moves; only time waits
        self.assertEqual(self.run_js("audioLog.contexts.length"), 0)
        self.assertIsNone(self.audio()["playing"])

    def test_every_way_of_starting(self):
        ways = {
            "tap right": lambda: self.tap(400, held=50),
            "tap left": lambda: self.tap(40, held=50),
            "long press": lambda: self.tap(200, held=3000),
            "button": lambda: self.press("#start"),
            "Space": lambda: self.chrome.key("Space"),
            "Enter": lambda: self.chrome.key("Enter"),
            "right": lambda: self.chrome.key("ArrowRight"),
            "left": lambda: self.chrome.key("ArrowLeft"),
            "focused": lambda: (
                self.run_js("document.getElementById('start').focus()"),
                self.chrome.key("Enter")),
        }
        for name, act in ways.items():
            with self.subTest(name):
                self.open(start=False)
                self.tick(25000)
                act()
                self.assertEqual(self.card(), "intro")
                self.assertFalse(self.shown("#start"))
                self.assertFalse(self.paused())
                self.assert_bars(0)
                self.assert_playing("intro")
                self.assertEqual(self.run_js("probe.windings()"), [])
                self.tick(2400)
                self.assertEqual(self.card(), "intro")
                self.tick(200)
                self.assertEqual(self.card(), "total")

    def test_a_progress_bar_starts_on_its_card(self):
        self.open(start=False)
        self.press(".progress button:nth-child(3)")
        self.assertEqual(self.card(), self.cards[2])
        self.assertFalse(self.shown("#start"))
        self.assert_playing(self.cards[2])

    def test_mute_can_be_set_before_starting(self):
        self.open(start=False)
        self.chrome.key("m")
        self.assertTrue(self.audio()["muted"])
        self.press("#mute")
        self.assertFalse(self.audio()["muted"])
        self.press("#mute")
        self.tick(20000)
        self.assertTrue(self.shown("#start"))
        self.assert_bars(0)
        self.chrome.key("Enter")
        self.assertTrue(self.audio()["muted"])
        self.assertEqual(self.run_js("probe.volume()"), 0)

    def test_hiding_the_window_does_not_start_it(self):
        self.open(start=False)
        self.hide(True)
        self.hide(False)
        self.tick(20000)
        self.assertTrue(self.shown("#start"))
        self.assertEqual(self.run_js("audioLog.contexts.length"), 0)


class MuteTests(SoundCase):
    def test_button_and_key(self):
        self.open()
        self.chrome.key("ArrowRight")  # a ten-second card
        loud = self.run_js("probe.volume()")
        self.assertGreater(loud, 0)
        self.assertLess(loud, 1)
        self.tick(3000)
        self.press("#mute")
        self.assertEqual(self.run_js("probe.volume()"), 0)
        self.assertEqual(self.run_js(
            "document.getElementById('mute').getAttribute('aria-pressed')"), "true")
        # Neither skipped, restarted nor paused.
        self.assertEqual(self.card(), "total")
        self.assertFalse(self.paused())
        self.assert_bars(1, .3)
        self.chrome.key("m")
        self.assertEqual(self.run_js("probe.volume()"), loud)
        self.chrome.key("m")
        self.chrome.key("m", repeat=True)
        self.assertEqual(self.run_js("probe.volume()"), 0)
        self.assertEqual(self.card(), "total")

    def test_mute_stays_across_cards_and_replay(self):
        self.open()
        self.chrome.key("m")
        for _ in range(len(self.cards)):
            self.chrome.key("ArrowRight")
        self.press("#replay")
        self.assertEqual(self.card(), "intro")
        self.assertTrue(self.audio()["muted"])
        self.assertEqual(self.run_js("probe.volume()"), 0)

    def test_after_a_click_space_still_pauses(self):
        self.open()
        self.press("#mute")
        self.chrome.key("Space")
        self.assertTrue(self.paused())
        self.assertTrue(self.audio()["muted"])

    def test_a_press_held_on_the_button_does_nothing_to_the_story(self):
        self.open()
        self.run_js("document.getElementById('mute').focus()")
        self.chrome.key("Space")  # a keyboard user pressing the button
        self.assertTrue(self.audio()["muted"])
        self.assertFalse(self.paused())

    def test_the_button_never_covers_a_card(self):
        self.open()
        for index, name in enumerate(self.cards):
            overlap = self.run_js("""(function () {
              window.story.show(%d); window.story.settle();
              var stage = document.getElementById('stage');
              stage.classList.remove('settled');
              var a = document.getElementById('mute').getBoundingClientRect();
              var b = document.querySelector('.card.active .content').getBoundingClientRect();
              stage.classList.add('settled');
              return a.width > 0 && a.left < b.right && a.top < b.bottom;
            })()""" % index)
            self.assertFalse(overlap, name)
            self.assertFalse(self.shown("#mute"), name)  # not in a settled picture


class PauseSoundTests(SoundCase):
    def test_space_holding_and_hiding_all_silence_and_resume(self):
        ways = {
            "space": (lambda: self.chrome.key("Space"),
                      lambda: self.chrome.key("Space")),
            "hold": (lambda: self.chrome.mouse("mousePressed", 400, 400),
                     lambda: self.chrome.mouse("mouseReleased", 400, 400)),
            "hidden": (lambda: self.hide(True), lambda: self.hide(False)),
        }
        for name, (pause, resume) in ways.items():
            with self.subTest(name):
                self.open()
                self.play("contacts")
                self.tick(1500)
                pause()
                self.assert_silent()
                resume()
                self.assertEqual(self.card(), "contacts")
                self.assert_playing("contacts")
                self.assertEqual(self.run_js("probe.windings()"), [])

    def test_resumes_in_step_with_the_card(self):
        self.open()
        self.play("contacts")
        slam, = [c for c in self.audio()["cues"] if c["kind"] == "slam"]
        self.tick(1000)
        self.chrome.key("Space")
        self.tick(20000)
        resumed = self.run_js("probe.now()")
        self.chrome.key("Space")
        self.tick(5000)
        # The low boom of the slam, once, as far ahead as the slam itself was.
        booms = self.starts(resumed, "probe.pitch(s) === 105")
        self.assertEqual(len(booms), 1)
        self.assertAlmostEqual(booms[0], slam["at"] - 1.0, delta=.003)

    def test_a_build_up_is_picked_up_half_way(self):
        self.open()
        self.play("contacts")
        build, = [c for c in self.audio()["cues"] if c["kind"] == "build"]
        middle = int(500 * (build["at"] + build["until"]))
        self.tick(middle)
        self.chrome.key("Space")
        resumed = self.run_js("probe.now()")
        self.chrome.key("Space")
        climbing = self.run_js(
            "audioLog.sources.filter(function (s) {"
            " return s.startAt >= %r - .001 && s.frequency &&"
            "   s.frequency.events.length === 2 &&"
            "   s.frequency.events[1][1] === 440; })"
            ".map(function (s) { return [s.startAt - %r, s.stopAt - %r,"
            "   probe.pitch(s)]; })" % (resumed, resumed, resumed))
        (start, stop, pitch), = climbing
        self.assertAlmostEqual(start, 0, delta=.003)
        self.assertAlmostEqual(stop, build["until"] - middle / 1000 + .02,
                               delta=.003)
        self.assertGreater(pitch, 150)  # already part of the way up from 110

    def test_a_card_paused_at_its_start_stays_silent(self):
        self.open()
        self.chrome.key("Space")
        self.assert_silent()

    def test_a_stalled_clock_is_caught_up(self):
        self.open()
        self.play("total")
        # The audio clock falls behind the card's, as after an interruption.
        self.run_js("(function (c) { var t = c.currentTime; Object.defineProperty("
                    "c, 'currentTime', { get: function () {"
                    " return t + (performance.now() / 1000 - t) * .5; } }); })"
                    "(audioLog.contexts[0])")
        self.tick(4000)
        state = self.audio()
        self.assertEqual((state["playing"], state["failure"]), ("total", None))
        self.assertLess(state["voices"], 80)


class AccentTests(SoundCase):
    def test_every_reveal_is_heard_when_it_is_seen(self):
        self.open()
        for name in self.cards:
            began = self.play(name)
            cues = self.audio()["cues"]
            self.assertTrue(cues, name)
            length = 2.5 if name == "intro" else 10
            self.tick(int(length * 1000) - 10)
            heard = self.starts(began)
            for cue in cues:
                self.assertLess(cue["at"], length, (name, cue))
                self.assertTrue(
                    any(abs(time - cue["at"]) < .003 for time in heard),
                    (name, cue))

    def test_cues_come_from_the_animation_delays(self):
        self.open()
        for name in ("contacts", "groups", "emojis", "words", "initiator"):
            self.play(name)
            cues = self.audio()["cues"]
            delays = self.run_js(
                "Array.from(document.querySelectorAll('.card.active .list .row'),"
                " function (r) { return parseFloat(r.style.getPropertyValue('--d')); })")
            slam, = [c for c in cues if c["kind"] == "slam"]
            build, = [c for c in cues if c["kind"] == "build"]
            self.assertAlmostEqual(slam["at"], delays[0] + .33, delta=.002)
            self.assertEqual(build["until"], slam["at"])
            self.assertLess(build["at"], slam["at"])
            rows = {c["rank"]: c["at"] for c in cues if c["kind"] == "row"}
            self.assertEqual(sorted(rows), list(range(2, len(delays) + 1)))
            for rank, time in rows.items():
                self.assertAlmostEqual(time, delays[rank - 1] + .22, delta=.002)
                self.assertLess(time, slam["at"])

    def test_which_accents_each_card_has(self):
        self.open()
        kinds = {}
        for name in self.cards:
            self.play(name)
            kinds[name] = {c["kind"] for c in self.audio()["cues"]}
            self.assertIn("headline", kinds[name], name)
        for name in ("contacts", "groups", "emojis", "words", "style", "initiator",
                     "three_am", "reply", "busiest_day"):
            self.assertLessEqual({"build", "slam"}, kinds[name], name)
        for name in ("total", "initiator", "reply", "busiest_day", "summary"):
            self.assertLessEqual({"tick", "land"}, kinds[name], name)
        self.assertIn("confetti", kinds["summary"])

    def test_ticks_slow_down_into_a_landing(self):
        self.open()
        self.play("total")
        cues = self.audio()["cues"]
        ticks = [c["at"] for c in cues if c["kind"] == "tick"]
        land, = [c["at"] for c in cues if c["kind"] == "land"]
        gaps = [b - a for a, b in zip(ticks, ticks[1:])]
        self.assertGreater(len(ticks), 10)
        self.assertGreater(gaps[-1], 3 * gaps[0])
        self.assertGreater(land, ticks[-1])
        delay = self.run_js(
            "parseFloat(document.querySelector('#card-total .huge')"
            ".style.getPropertyValue('--d'))")
        self.assertAlmostEqual(land, delay + 2.25, delta=.002)

    def test_cards_differ_and_the_night_is_calm(self):
        self.open()
        scores = {}
        for name in self.cards:
            began = self.play(name)
            self.tick(2490 if name == "intro" else 9990)
            scores[name] = self.run_js(
                "audioLog.sources.filter(function (s) { return s.startAt >= %r; })"
                ".map(function (s) { return [Math.round((s.startAt - %r) * 100),"
                " Math.round(probe.pitch(s))].join(); }).join(';')"
                % (began, began))
        self.assertEqual(len(set(scores.values())), len(self.cards))
        sizes = {name: score.count(";") for name, score in scores.items()
                 if name != "intro"}  # which is short
        self.assertEqual(min(sizes, key=sizes.get), "three_am")

    def test_reduced_motion_has_music_but_no_accents(self):
        self.open(reduced=True)
        self.play("contacts")
        self.assert_playing("contacts")
        self.tick(5000)
        self.assertEqual(self.run_js(
            "audioLog.sources.filter(function (s) {"
            " return probe.pitch(s) === 105; }).length"), 0)


class SkipTests(SoundCase):
    def check_winding(self, act, way, card):
        before = self.count()
        at = self.run_js("probe.now()")
        act()
        self.assertEqual(self.card(), card)
        self.assertEqual(self.run_js("probe.windings(%d)" % before), [way])
        self.tick(1500)
        new = self.run_js(
            "audioLog.sources.slice(%d).map(function (s) {"
            " return [s.startAt - %r, s.stopAt - %r]; })" % (before, at, at))
        tape = [pair for pair in new if pair[0] < .33]
        music = [pair for pair in new if pair[0] >= .33]
        self.assertEqual(len(tape), 3)  # the sweep, its air and its reels
        for start, stop in tape:
            self.assertAlmostEqual(start, 0, delta=.003)
            self.assertLess(stop, .4)
        self.assertGreater(len(music), 5)
        self.assert_playing(card)

    def test_forward_and_back(self):
        self.open()
        self.tick(2000)
        self.check_winding(lambda: self.chrome.key("ArrowRight"), 1, "total")
        self.check_winding(lambda: self.tap(400), 1, "contacts")
        self.check_winding(lambda: self.chrome.key("ArrowLeft"), -1, "total")
        self.check_winding(lambda: self.tap(40), -1, "intro")
        self.check_winding(lambda: self.chrome.key("ArrowLeft"), -1, "intro")
        self.check_winding(
            lambda: self.press(".progress button:nth-child(5)"), 1, self.cards[4])

    def test_the_old_card_is_cut_off_at_once(self):
        self.open()
        self.play("contacts")
        self.tick(5000)
        old = self.count()
        at = self.run_js("probe.now()")
        self.chrome.key("ArrowRight")
        late = self.run_js(
            "audioLog.sources.slice(0, %d).filter(function (s) {"
            " return !s.ended && s.stopAt > %r + .05; }).length" % (old, at))
        self.assertEqual(late, 0)

    def test_moving_on_by_itself_makes_no_tape_sound(self):
        self.open()
        for _ in self.cards:
            self.tick(10001)
        self.assertEqual(self.run_js("probe.windings()"), [])

    def test_the_story_ends_in_silence_and_replay_restarts_it(self):
        self.open()
        for _ in self.cards:
            self.tick(10001)
        self.assertTrue(self.replay_shown())
        self.assertIsNone(self.audio()["playing"])
        self.tick(2000)
        self.assert_silent()
        self.check_winding(lambda: self.press("#replay"), -1, "intro")
        self.assert_bars(0, .6)

    def test_skipping_past_the_end(self):
        self.open()
        self.play("summary")
        before = self.count()
        self.chrome.key("ArrowRight")
        self.assertTrue(self.replay_shown())
        self.assertEqual(self.run_js("probe.windings(%d)" % before), [1])
        self.assertEqual(self.count(), before + 3)
        self.tick(1000)
        self.chrome.key("ArrowRight")  # nowhere to go: no sound
        self.assertEqual(self.count(), before + 3)
        self.assert_silent()

    def test_rapid_skipping_neither_stacks_nor_leaks(self):
        self.open()
        most = 0
        for key, gap in (("ArrowRight", 0), ("ArrowLeft", 0),
                         ("ArrowRight", 15), ("ArrowLeft", 90),
                         ("ArrowRight", 400)):
            for _ in range(15):
                self.chrome.key(key)
                self.tick(gap)
                live, tapes = self.run_js(
                    "[probe.live(), audioLog.sources.filter(function (s) {"
                    " return !s.ended && s.stopAt > probe.now() + .06 &&"
                    " s.frequency && s.frequency.events.length === 2 &&"
                    " Math.max(s.frequency.events[0][1],"
                    "   s.frequency.events[1][1]) === 2100; }).length]")
                self.assertLessEqual(tapes, 1)
                most = max(most, live)
        # One card's look-ahead and one tape sound, never a pile of them.
        self.assertLess(most, 40)
        self.assertGreater(self.count(), 100)
        self.chrome.key("Space")
        if not self.paused():  # the last arrow may have ended the story
            self.chrome.key("Space")
        self.tick(2000)
        self.assert_silent()

    def test_rapid_tapping(self):
        self.open()
        for _ in range(30):
            self.tap(400, held=5)
            self.tap(40, held=5)
        self.assert_playing("intro")
        self.hide(True)
        self.assert_silent()


class SettleTests(SoundCase):
    def test_settling_before_a_tap_never_touches_audio(self):
        self.open(start=False)
        for index in range(len(self.cards)):
            self.run_js("window.story.show(%d); window.story.settle()" % index)
        self.tick(30000)
        self.assertEqual(self.run_js("audioLog.contexts.length"), 0)
        self.assertFalse(self.shown("#start"))

    def test_settling_while_playing_silences(self):
        self.open()
        self.play("summary")
        self.tick(2000)
        self.run_js("window.story.settle()")
        self.assert_silent()


class FallbackTests(SoundCase):
    def check_story_without_sound(self, script):
        self.open(sound=script, start=False, helpers=False)
        self.assertTrue(self.shown("#start"))
        self.tap(200, held=20)
        self.assertEqual(self.card(), "intro")
        self.tick(10001)
        self.assertEqual(self.card(), "total")
        self.chrome.key("Space")
        self.assertTrue(self.paused())
        self.chrome.key("Space")
        self.chrome.key("ArrowRight")
        self.chrome.key("ArrowLeft")
        self.chrome.key("m")
        self.assertEqual(self.card(), "total")
        for _ in self.cards:
            self.tick(10001)
        self.press("#replay")
        self.assertEqual(self.card(), "intro")
        self.run_js("window.story.settle()")
        state = self.audio()
        self.assertFalse(state["available"])
        self.assertEqual(state["voices"], 0)
        self.assertFalse(self.shown("#mute"))
        return state

    def test_no_web_audio(self):
        state = self.check_story_without_sound(
            "window.AudioContext = window.webkitAudioContext = undefined;")
        self.assertIsNone(state["failure"])
        self.assertNotIn("M to mute", self.run_js(
            "document.getElementById('card-intro').textContent"))

    def test_audio_that_cannot_be_made(self):
        state = self.check_story_without_sound(
            "window.AudioContext = function () { throw new Error('no device'); };")
        self.assertIn("no device", state["failure"])

    def test_audio_that_fails_part_way(self):
        state = self.check_story_without_sound(
            browser.FAKE_AUDIO + "window.AudioContext.prototype.createOscillator ="
            " function () { throw new Error('broke'); };")
        self.assertIn("broke", state["failure"])


class RealAudioTests(SoundCase):
    """Chrome's own Web Audio, in real time."""

    def test_the_real_clocks_stay_together(self):
        self.open(sound="", clock=False, helpers=False, start=False)
        self.chrome.key("Enter")
        self.chrome.key("ArrowRight")  # a ten-second card, with time to spare
        # While the audio device wakes, the music may start over a few times; how
        # often depends on the machine. After that it must not.
        self.chrome.wait("window.story.audio().time > 1", 5)
        begun = self.audio()["starts"]
        self.assertGreater(begun, 0)
        time.sleep(1.2)
        state = self.audio()
        self.assertEqual((state["playing"], state["failure"]), ("total", None))
        # Parting company would have started the music over.
        self.assertEqual(state["starts"], begun)

    def test_the_real_thing_plays_pauses_and_skips(self):
        self.open(sound="", clock=False, helpers=False, start=False)
        self.chrome.key("Enter")
        self.chrome.wait("window.story.audio().context === 'running' &&"
                         " window.story.audio().time > .3 &&"
                         " window.story.audio().voices > 0", 5)
        for _ in range(12):
            self.chrome.key("ArrowRight")
        for _ in range(12):
            self.chrome.key("ArrowLeft")
        self.chrome.key("ArrowRight")
        self.chrome.wait("window.story.audio().voices > 0", 5)
        self.chrome.key("Space")
        self.chrome.wait("window.story.audio().voices === 0", 5)
        self.assertIsNone(self.audio()["failure"])


# Chrome renders the real graph into memory instead of the speakers. It stops
# every 50 ms of audio so that the story's fake clock can keep pace.
OFFLINE_AUDIO = """
window.AudioContext = function () {
  var context = new OfflineAudioContext(1, 44100 * window.length_, 44100);
  context.proceed = context.resume.bind(context);
  context.resume = function () { return Promise.resolve(); };
  Object.defineProperty(context, "state", { get: function () { return "running"; } });
  return (window.offline = context);
};
window.render = function (actions) {
  var context = window.offline, step = .05, count = 1;
  function arm() {
    if (count * step >= window.length_) { return; }
    context.suspend(count * step).then(function () {
      window.tick(50);
      (actions[count] || function () {})();
      count++;
      arm();
      context.proceed();
    });
  }
  arm();
  context.startRendering().then(function (buffer) {
    var data = buffer.getChannelData(0), size = 4410, parts = [];
    for (var i = 0; i + size <= data.length; i += size) {
      var peak = 0, sum = 0;
      for (var j = i; j < i + size; j++) {
        peak = Math.max(peak, Math.abs(data[j]));
        sum += data[j] * data[j];
      }
      parts.push([peak, sum / size]);
    }
    window.result = parts; // one [peak, mean square] each tenth of a second
  });
};
"""


class LoudnessTests(SoundCase):
    def test_the_whole_story_is_audible_calm_at_night_and_never_clips(self):
        cards = len(self.cards)
        end = 10 * cards - 7.5  # the intro is short; then replay, a flurry of skips, mute and pause
        self.open(sound="window.length_ = %f;" % (end + 12) + OFFLINE_AUDIO,
                  helpers=False)
        self.run_js("""(function () {
          function key(name) {
            window.dispatchEvent(new KeyboardEvent('keydown', { key: name }));
          }
          var actions = {};
          function at(second, action) { actions[Math.round(second * 20)] = action; }
          at(%(end)s + 1, function () { document.getElementById('replay').click(); });
          for (var i = 0; i < 30; i++) {
            at(%(end)s + 2 + i * .1,
              key.bind(null, i %% 3 === 2 ? 'ArrowLeft' : 'ArrowRight'));
          }
          at(%(end)s + 7, key.bind(null, 'm'));
          at(%(end)s + 8, key.bind(null, 'm'));
          at(%(end)s + 9.5, key.bind(null, ' '));
          at(%(end)s + 11, key.bind(null, ' '));
          window.render(actions);
          return true;
        })()""" % {"end": end})
        self.chrome.wait("!!window.result", 60)
        parts = self.run_js("window.result")
        self.assertIsNone(self.audio()["failure"])

        def loudness(start, stop):
            span = parts[int(start * 10):int(stop * 10)]
            return (sum(mean for _, mean in span) / len(span)) ** .5

        peak = max(top for top, _ in parts)
        levels = {name: loudness(max(0, 10 * i - 7.5), 10 * i + 2.5)
                  for i, name in enumerate(self.cards)}
        if os.environ.get("IMW_LEVELS"):
            print("\npeak %.3f" % peak)
            for name, level in levels.items():
                print("%-12s rms %.3f" % (name, level))
        self.assertLess(peak, .9)  # room to spare: nothing clips
        for name, level in levels.items():
            self.assertGreater(level, .02, name)
            self.assertLess(level, .3, name)
        others = [level for name, level in levels.items() if name != "three_am"]
        self.assertLess(levels["three_am"], .85 * min(others))
        self.assertLess(loudness(end + .4, end + 1), .001)  # after the ending
        self.assertGreater(loudness(end + 1.1, end + 2), .01)  # replayed
        self.assertGreater(loudness(end + 6, end + 7), .01)
        self.assertLess(loudness(end + 7.2, end + 8), .0001)  # muted
        self.assertGreater(loudness(end + 8.1, end + 9.5), .01)
        self.assertLess(loudness(end + 9.8, end + 11), .0001)  # paused
        self.assertGreater(loudness(end + 11.1, end + 12), .01)  # resumed


if __name__ == "__main__":
    unittest.main()
