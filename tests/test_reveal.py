"""Nothing gives a card's winner away before it slams in.

The card's animations are held at chosen moments, and only what can then be seen
is read. Synthetic data only. Needs Google Chrome (or IMW_CHROME).
"""
import copy
import json
import os
import pathlib
import tempfile
import unittest

from imw import render
from tests import browser
from tests.test_story import LONG_NAME, StoryCase, full_result

# The text a viewer can see on the card on screen: every text node whose
# ancestors leave it any opacity.
SEEN = """
window.seen = function () {
  var card = document.querySelector('.card.active');
  var walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
  var found = [];
  while (walker.nextNode()) {
    var opacity = 1;
    for (var node = walker.currentNode.parentElement; node; node = node.parentElement) {
      var style = getComputedStyle(node);
      if (style.display === 'none' || style.visibility === 'hidden') { opacity = 0; }
      opacity *= Number(style.opacity);
    }
    if (opacity > .01 && walker.currentNode.textContent.trim()) {
      found.push(walker.currentNode.textContent);
    }
  }
  return found.join('|');
};
window.hold = function (ms) {
  document.getAnimations().forEach(function (a) {
    a.pause();
    a.currentTime = ms;
  });
};
"""

SUSPENSE = ("contacts", "groups", "emojis", "words", "style", "reply", "initiator",
            "busiest_day", "three_am")


class RevealCase(StoryCase):
    def start(self, name):
        """Show a card with no transition, ready to be held at any moment."""
        index = self.cards.index(name)
        self.run_js(SEEN + "window.story.show(%d); window.story.show(%d)"
                    % (index, index))

    def seen_at(self, ms):
        return self.run_js("window.hold(%d); window.seen()" % ms)

    def cues(self):
        return self.run_js("window.story.audio().cues")

    def slam(self):
        found, = [c["at"] for c in self.cues() if c["kind"] == "slam"]
        return found

    def copy(self):
        return self.run_js(
            "JSON.parse(document.getElementById('data').textContent).copy")

    def given_away(self, secrets, seen):
        """The secrets showing in seen. A single word must be a text of its own
        (a headline's words are), so that ordinary words may recur."""
        texts = seen.split("|")
        return [secret for secret in secrets
                if (secret in texts if secret.isalpha() else secret in seen)]

    def winners(self):
        """{card: the strings that would give its winner away}."""
        result = self.result
        copy_ = self.copy()

        def headline(card):  # words that its teaser does not share
            teaser = copy_[card].get("teaser", "").split()
            return [w for w in copy_[card]["headline"].split()
                    if len(w) > 3 and w not in teaser]

        def card(name, *secrets):
            return list(secrets) + [copy_[name]["verdict"]] + headline(name)

        return {
            "contacts": card("contacts", result["top_contacts"][0]["name"]),
            "groups": card("groups", result["top_groups"][0]["label"]),
            "emojis": card("emojis", result["top_emojis"][0]["emoji"]),
            "words": card("words", result["top_words"][0]["word"]),
            "style": card("style"),
            # Its numbers are the clue, shown on the way to the name.
            "reply": [result["reply"]["name"]] + headline("reply"),
            "initiator": card(
                "initiator", result["initiator"]["top_contacts"][0]["name"]),
            "busiest_day": card("busiest_day", "March 10"),
            "three_am": [LONG_NAME, copy_["three_am"]["verdict"]],
        }


class RevealTests(RevealCase):
    def test_nothing_of_the_winner_shows_before_the_slam(self):
        self.open()
        winners = self.winners()
        self.assertEqual(set(winners), set(SUSPENSE))
        for name in SUSPENSE:
            with self.subTest(name):
                self.start(name)
                hit = int(1000 * self.slam())
                # The entrance of the winner begins a third of a second before.
                before = list(range(0, hit - 330, 150)) + [hit - 340]
                for moment in before:
                    seen = self.seen_at(moment)
                    self.assertEqual(
                        self.given_away(winners[name], seen), [], (name, moment))
                seen = self.seen_at(9000)
                self.assertEqual(
                    self.given_away(winners[name], seen), winners[name], name)

    def test_the_countdown_runs_to_the_winner(self):
        self.open()
        self.start("contacts")
        rows = [r["name"] for r in self.result["top_contacts"]]
        hit = self.slam()
        arrivals = {c["rank"]: c["at"]
                    for c in self.cues() if c["kind"] == "row"}
        self.assertEqual(sorted(arrivals, key=arrivals.get), [5, 4, 3, 2])
        seen = self.seen_at(int(1000 * hit) - 340)
        for name in rows[1:]:
            self.assertIn(name, seen)
        self.assertNotIn(rows[0], seen)

    def test_the_name_or_date_comes_last(self):
        self.open()
        for name, leading in (
                ("reply", "no reply within 12 hours"),
                ("busiest_day", "in one day"),
                ("three_am", "of your messages together")):
            with self.subTest(name):
                self.start(name)
                seen = self.seen_at(int(1000 * self.slam()) - 340)
                self.assertIn(leading, seen)

    def test_the_teaser_gives_way_to_the_headline(self):
        self.open()
        copy_ = self.copy()
        for name in SUSPENSE:
            if "teaser" not in copy_[name]:
                continue
            self.start(name)
            hit = int(1000 * self.slam())
            opacity = ("window.hold(%d); Number(getComputedStyle(document."
                       "querySelector('.card.active .teaser')).opacity)")
            self.assertEqual(self.run_js(opacity % (hit - 400)), 1, name)
            self.assertEqual(self.run_js(opacity % (hit + 10)), 0, name)

    def test_nothing_jumps(self):
        self.open()
        measure = (
            "window.hold(%d); Array.from(document.querySelector("
            "'.card.active .content').children, function (c) {"
            " return [c.offsetTop, c.offsetHeight, c.offsetLeft]; })")
        for name in SUSPENSE:
            self.start(name)
            first = self.run_js(measure % 0)
            self.assertEqual(self.run_js(measure % 9000), first, name)

    def test_there_is_time_to_read(self):
        self.open()
        for name in self.cards:
            self.start(name)
            latest = self.run_js(
                "Math.max(0, ...Array.from(document.querySelectorAll("
                "'.card.active .content .in, .card.active .content .word,"
                " .card.active .content .burst'), function (n) {"
                " return parseFloat(n.style.getPropertyValue('--d') ||"
                " n.parentElement.style.getPropertyValue('--d')) || 0; }))")
            # Whatever comes last is in by seven seconds of the ten.
            self.assertLess(latest + .85, 7, name)

    def test_settled_and_reduced_motion_show_the_end(self):
        for reduced in (False, True):
            self.open(reduced=reduced)
            winners = self.winners()
            for name in SUSPENSE:
                with self.subTest(name, reduced=reduced):
                    self.start(name)
                    if not reduced:
                        self.run_js("window.story.settle()")
                    seen = self.run_js("window.seen()")
                    for secret in winners[name]:
                        self.assertIn(secret, seen)
                    teaser = self.copy()[name].get("teaser")
                    if teaser:
                        self.assertNotIn(teaser.split()[0] + "|", seen)
                        self.assertEqual(self.run_js(
                            "getComputedStyle(document.querySelector("
                            "'.card.active .teaser')).opacity"), "0")

    def test_the_music_waits_too(self):
        self.open()
        for name in SUSPENSE:
            self.start(name)
            hit = self.slam()
            early = {c["kind"] for c in self.cues() if c["at"] < hit}
            self.assertFalse({"slam", "reveal", "burst"} & early, name)


class DisguiseTests(RevealCase):
    """The same stories with other winners, and an emoji that could be mistaken
    for a decoration."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        other = copy.deepcopy(full_result())
        long_name = "Wilhelmina Oyelaran"
        other["top_contacts"][0]["name"] = long_name
        other["initiator"]["top_contacts"][0]["name"] = long_name
        other["top_groups"][0]["label"] = "A very much longer group name"
        other["top_emojis"][0]["emoji"] = "✨"
        other["top_words"][0]["word"] = "extraordinarily"
        other["reply"].update(kind="fanned", name=long_name)
        other["awards"]["three_am_bestie"]["name"] = "Bo"
        other["busiest_day"]["date"] = "2025-11-29"
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        path = os.path.join(folder.name, "other.html")
        render.write_html(path, 2025, other)
        cls.other = pathlib.Path(path).as_uri()

    def leading(self):
        """Every card's cues up to its slam."""
        found = {}
        for name in SUSPENSE:
            self.start(name)
            hit = self.slam()
            found[name] = [c for c in self.cues() if c["at"] < hit]
        return found

    def test_the_cues_before_the_slam_do_not_depend_on_who_won(self):
        self.open()
        first = self.leading()
        self.chrome.open(self.other, script=browser.FAKE_AUDIO)
        self.chrome.key("Enter")
        second = self.leading()
        # A count ticks as often as its number is large, which is no secret.
        self.assertEqual(second, first)

    def test_no_decoration_shows_the_top_emoji(self):
        self.chrome.open(self.other, script=browser.FAKE_AUDIO)
        self.chrome.key("Enter")
        self.start("emojis")
        for moment in (0, 800, 2000, int(1000 * self.slam()) - 340):
            self.assertNotIn("✨", self.seen_at(moment))
        self.assertIn("✨", self.seen_at(9000))


if __name__ == "__main__":
    unittest.main()
