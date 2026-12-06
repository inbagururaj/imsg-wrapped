import contextlib
import io
import json
import os
import pathlib
import re
import tempfile
import unittest
from datetime import datetime, timezone
from html.parser import HTMLParser
from unittest import mock

import wrapped
from imw import render, stats
from tests import fixtures
from tests.fixtures import apple_date, build_address_book
from tests.test_stats import PAT, PAT_EMAIL, SAM, STRANGER, Maker, book, named

HOSTILE = (
    "</script><script>alert(1)</script>",
    "</SCRIPT ><img src=x onerror=alert(2)>",
    "<!--<script>",
    "\"'&amp;\\ \u2028\u2029 \u202e \x00 \ud800",
    "__DATA_JSON__ __YEAR__",
)


class Page(HTMLParser):
    """The elements of a page, and the raw text of its scripts and styles."""

    def __init__(self, html):
        super().__init__()
        self.elements = []
        self.blocks = []  # (tag, attributes, text)
        self._open = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))
        if tag in ("script", "style"):
            self._open = (tag, dict(attrs), [])

    def handle_data(self, data):
        if self._open:
            self._open[2].append(data)

    def handle_endtag(self, tag):
        if self._open and tag == self._open[0]:
            self.blocks.append(
                (tag, self._open[1], "".join(self._open[2])))
            self._open = None

    def data(self):
        text, = [t for tag, attrs, t in self.blocks
                 if attrs.get("type") == "application/json"]
        return json.loads(text)


def sample_messages():
    msg = Maker()
    messages = [msg(handle=PAT, me=i % 2 == 0, text="pineapple 🍍")
                for i in range(12)]
    messages += [msg(handle=SAM, me=i % 2 == 0) for i in range(4)]
    messages += [msg(group=1, me=True, name="Trip", text="volcano")
                 for _ in range(6)]
    return messages


def sample_result():
    return stats.compute_stats(sample_messages(), book())


ALL_CARDS = (
    "intro", "total", "contacts", "groups", "emojis", "words", "style",
    "early_bird", "three_am", "reply", "initiator", "busiest_day", "summary")


def every_card(timing="early_bird_duo"):
    """Stats in which every card has something to say."""
    result = sample_result()
    winner = {"name": "Pat", "percent": 50.0, "score": 2.0, "z": 3.0}
    result["awards"] = {"early_bird_duo": winner, "three_am_bestie": winner}
    result["timing_award"] = timing
    result["reply"] = {
        "kind": "fanned", "name": "Sam", "unanswered": 18, "turns": 60,
        "percent": 30.0, "average": 12.0, "z": 4.29}
    result["top_words"] = [
        {"word": "volcano", "count": 6, "could_be_name": False}]
    return result


class EscapingTests(unittest.TestCase):
    def test_hostile_names_stay_inside_the_data(self):
        result = sample_result()
        for row, name in zip(result["top_groups"], HOSTILE):
            row["label"] = name
        result["top_groups"] = [
            dict(result["top_groups"][0], label=name) for name in HOSTILE]
        result["top_contacts"][0]["name"] = HOSTILE[0]
        result["awards"]["three_am_bestie"] = {
            "name": HOSTILE[1], "percent": 50.0, "score": 2.0, "z": 3.0}
        result["timing_award"] = "three_am_bestie"
        result["reply"] = {"kind": "reach_out", "name": HOSTILE[2],
                           "earlier": 90, "later": 3}

        html = render.render_html(2025, result)
        plain = render.render_html(2025, sample_result())
        page = Page(html)
        self.assertEqual([tag for tag, _ in page.elements],
                         [tag for tag, _ in Page(plain).elements])
        self.assertEqual(len(page.blocks), len(Page(plain).blocks))
        self.assertEqual(html.lower().count("</script"), 2)
        self.assertNotIn("<img", html)
        self.assertNotIn("alert(1)</", html)
        self.assertEqual(page.data()["stats"], result)
        html.encode("utf-8")  # even a lone surrogate can be written

    def test_embedded_json_has_no_markup_characters(self):
        text = render.embed_json({"a": HOSTILE})
        for char in "<>&\u2028\u2029":
            self.assertNotIn(char, text)
        self.assertEqual(json.loads(text), {"a": list(HOSTILE)})

    def test_hostile_names_from_the_databases(self):
        contacts = named({PAT: HOSTILE[0], SAM: HOSTILE[1]})
        result = stats.compute_stats(sample_messages(), contacts)
        page = Page(render.render_html(2025, result))
        self.assertEqual(
            [r["name"] for r in page.data()["stats"]["top_contacts"]],
            [HOSTILE[0], HOSTILE[1]])
        self.assertEqual(sum(tag == "script" for tag, _ in page.elements), 2)

    def test_hostile_names_in_headlines(self):
        result = sample_result()
        result["top_contacts"][0]["name"] = "<b>&</b>"
        html = render.render_html(2025, result)
        self.assertEqual(Page(html).data()["copy"]["contacts"]["headline"],
                         "<b>&</b> tops the list.")
        self.assertNotIn("<b>", html)

    def test_script_never_parses_markup(self):
        template = ""
        for path in (render.TEMPLATE_PATH, render.SOUNDTRACK_PATH,
                     render.SHARE_PATH):
            with open(path, encoding="utf-8") as handle:
                template += handle.read()
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                     "document.write", "DOMParser", "createContextualFragment",
                     "eval(", "Function("):
            self.assertNotIn(sink, template)
        self.assertIn("textContent", template)


class SelfContainedTests(unittest.TestCase):
    def test_no_external_references(self):
        for result in (sample_result(), stats.compute_stats([])):
            html = render.render_html(2025, result)
            self.assertIsNone(re.search(r"(?i)https?:", html))
            for reference in (r"url\s*\(", r"@import", r"[\"'(=]\s*//\w",
                              r"\bfetch\s*\(", r"XMLHttpRequest", r"WebSocket",
                              r"sendBeacon", r"\bimport\s*\("):
                self.assertIsNone(re.search(reference, html), reference)
            for tag, attrs in Page(html).elements:
                self.assertNotIn(
                    tag, ("link", "img", "iframe", "object", "embed", "audio",
                          "video", "source", "base", "form"))
                self.assertFalse({"src", "href", "srcset", "action"} & set(attrs),
                                 (tag, attrs))

    def test_pictures_need_nothing_more_from_the_policy(self):
        policy, = [
            attrs["content"] for tag, attrs in
            Page(render.render_html(2025, sample_result())).elements
            if attrs.get("http-equiv") == "Content-Security-Policy"]
        self.assertEqual(
            policy, "default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")

    def test_policy_forbids_loading(self):
        policies = [
            attrs["content"] for tag, attrs in
            Page(render.render_html(2025, sample_result())).elements
            if attrs.get("http-equiv") == "Content-Security-Policy"]
        self.assertEqual(len(policies), 1)
        self.assertIn("default-src 'none'", policies[0])

    def test_motion_respects_the_reduced_motion_preference(self):
        style, = [t for tag, _, t in Page(
            render.render_html(2025, sample_result())).blocks if tag == "style"]
        start = style.index("@media (prefers-reduced-motion: no-preference) {")
        end = style.index("\n}\n", start)
        outside = style[:start] + style[end:]
        self.assertEqual(
            re.findall(r"(?<![\w-])(?:animation|transition)[\w-]*\s*:[^;]*;",
                       outside),
            ["animation: none !important;"])
        self.assertIn("animation:", style[start:end])
        with open(render.TEMPLATE_PATH, encoding="utf-8") as handle:
            self.assertIn("(prefers-reduced-motion: reduce)", handle.read())

    def test_placeholders_are_filled(self):
        html = render.render_html(2025, sample_result())
        self.assertNotIn(render.DATA_MARK, html)
        self.assertNotIn(render.YEAR_MARK, html)
        self.assertIn("<title>iMessage Wrapped 2025</title>", html)

    def test_the_soundtrack_is_part_of_the_page(self):
        page = Page(render.render_html(2025, sample_result()))
        script, = [t for tag, attrs, t in page.blocks
                   if tag == "script" and not attrs]
        self.assertIn("function createSoundtrack(", script)
        self.assertNotIn(render.SOUNDTRACK_MARK, script)
        with open(render.SOUNDTRACK_PATH, encoding="utf-8") as handle:
            source = handle.read()
        # Synthesized on the spot: nothing is decoded, loaded or run elsewhere.
        for loader in ("decodeAudioData", "new Audio(", "audioWorklet",
                       "createMediaElementSource", "Worker", "data:", "blob:"):
            self.assertNotIn(loader, source)
        for card in ALL_CARDS:
            self.assertRegex(source, r"\n    %s: \{\n      bpm: " % card)
        self.assertIn("function createPictures(", script)
        self.assertNotIn(render.SHARE_MARK, script)

    def test_every_card_has_a_builder_and_a_gradient(self):
        with open(render.TEMPLATE_PATH, encoding="utf-8") as handle:
            template = handle.read()
        cards = []
        for timing in ("early_bird_duo", "three_am_bestie"):
            shown = render.card_ids(every_card(timing))
            self.assertEqual(len(shown), len(ALL_CARDS) - 1)
            cards += [card for card in shown if card not in cards]
        self.assertEqual(sorted(cards), sorted(ALL_CARDS))
        gradients = set()
        for card in cards:
            for part in ("builders", "moments"):
                block = template[template.index("var %s = {" % part):]
                self.assertRegex(block, r"\n    %s: function \(" % card)
            found = re.search(
                r"\.card--%s \{ background: (linear-gradient.*?); \}" % card,
                template)
            self.assertIsNotNone(found, card)
            gradients.add(found.group(1))
        self.assertEqual(len(gradients), len(cards))


class CardSelectionTests(unittest.TestCase):
    def test_order_and_null_awards(self):
        result = sample_result()
        self.assertEqual(result["awards"], {
            "early_bird_duo": None, "three_am_bestie": None})
        self.assertIsNone(result["timing_award"])
        self.assertIsNone(result["reply"])
        self.assertEqual(
            render.card_ids(result),
            ["intro", "total", "contacts", "groups", "emojis", "words",
             "style", "initiator", "busiest_day", "summary"])
        self.assertEqual(
            Page(render.render_html(2025, result)).data()["cards"],
            render.card_ids(result))

    def test_only_one_timing_card(self):
        for award, card, other in (
                ("early_bird_duo", "early_bird", "three_am"),
                ("three_am_bestie", "three_am", "early_bird")):
            cards = render.card_ids(every_card(award))
            self.assertIn(card, cards)
            self.assertNotIn(other, cards)
            self.assertEqual(cards[cards.index(card) + 1:][:2],
                             ["reply", "initiator"])
        cards = render.card_ids(every_card(None))
        self.assertFalse({"early_bird", "three_am"} & set(cards))

    def test_empty_year(self):
        result = stats.compute_stats([])
        self.assertEqual(render.card_ids(result), ["intro"])
        data = Page(render.render_html(2025, result)).data()
        self.assertEqual(data["cards"], ["intro"])
        self.assertIsNone(data["stats"]["busiest_day"])

    def test_empty_sections_are_skipped(self):
        msg = Maker()
        result = stats.compute_stats([msg(group=1)])
        self.assertEqual(render.card_ids(result),
                         ["intro", "total", "groups", "busiest_day",
                          "summary"])


NIGHT = datetime(2025, 3, 11, 2, tzinfo=timezone.utc)


class ExcludeTests(unittest.TestCase):
    def messages(self):
        msg = Maker()
        messages = [msg(NIGHT, handle=PAT, me=i % 2 == 0,
                        text="pineapple 🍍") for i in range(100)]
        messages += [msg(handle=PAT_EMAIL, me=True, text="pineapple")
                     for _ in range(5)]
        messages.append(msg(NIGHT, handle=PAT, me=True, tapback=2001))
        messages += [msg(handle=SAM, me=i % 2 == 0) for i in range(100)]
        messages += [msg(handle=STRANGER, me=True) for _ in range(3)]
        messages.append(msg(group=1, members=(PAT, SAM)))
        return messages

    def run_stats(self, *exclude):
        return stats.compute_stats(self.messages(), book(), exclude=exclude)

    def test_by_name_removes_every_trace_of_the_one_on_one(self):
        self.assertEqual(
            self.run_stats()["awards"]["three_am_bestie"]["name"], "Pat")
        result = self.run_stats("pAT")
        self.assertEqual(result["totals"]["total"], 104)
        self.assertEqual([r["name"] for r in result["top_contacts"]],
                         ["Sam", STRANGER])
        self.assertEqual(result["top_emojis"], [])
        self.assertEqual(result["top_words"], [])
        self.assertIsNone(result["awards"]["three_am_bestie"])
        self.assertEqual(result["initiator"]["conversations"], 2)
        self.assertEqual(result["busiest_day"]["date"], "2025-03-10")
        self.assertEqual(result["coverage"]["top_contacts_count"], 2)
        # Group chats are not 1-on-1, so they and their labels stay.
        self.assertEqual(result["top_groups"][0]["label"], "Pat, Sam")

    def test_by_any_handle_removes_the_whole_contact(self):
        expected = self.run_stats("Pat")
        for entry in (PAT, PAT_EMAIL.upper(), " pat "):
            self.assertEqual(self.run_stats(entry), expected, entry)

    def test_unsaved_handle_and_repeats(self):
        result = self.run_stats(STRANGER, "SAM", "Pat")
        self.assertEqual(result["totals"],
                         {"total": 1, "sent": 0, "received": 1})
        self.assertEqual(result["top_contacts"], [])
        self.assertEqual(result["senders"]["unsaved"],
                         {"senders": 0, "messages": 0})

    def test_no_partial_matches_and_unmatched_are_reported(self):
        self.assertEqual(self.run_stats("Pa", "nobody", ""), self.run_stats())
        _, unmatched = stats.find_excluded(
            self.messages(), book(), ["Pa", "sam"])
        self.assertEqual(unmatched, ["Pa"])


class HiddenNamesTests(unittest.TestCase):
    SECRETS = ("Pat", "Sam", "Trip", "volcano", "zelda", "+1555", "@",
               "Friend A", "Group A", "\u2022")

    def hidden(self, result):
        return Page(render.render_html(2025, result)).data()["hidden"]

    def assert_nameless(self, data):
        text = json.dumps(data, ensure_ascii=False)
        for secret in self.SECRETS:
            self.assertNotIn(secret, text)

    def test_nothing_that_names_anyone_is_carried_over(self):
        for timing in ("early_bird_duo", "three_am_bestie"):
            result = every_card(timing)
            result["top_contacts"][1]["name"] = STRANGER
            result["top_words"].append({"word": "zelda", "count": 5})
            before = json.dumps(result)
            self.assert_nameless(self.hidden(result))
            self.assertEqual(json.dumps(result), before)  # a copy

    def test_whatever_else_a_row_holds_stays_behind(self):
        result = every_card()
        for row in (result["top_contacts"][0], result["top_groups"][0],
                    result["reply"], result["awards"]["early_bird_duo"],
                    result["initiator"], result["writing"],
                    result["concentration"], result["group_overview"]):
            row["something_new"] = "zelda"
        self.assert_nameless(self.hidden(result))

    def test_the_numbers_come_from_the_stats(self):
        result = every_card()
        hidden = self.hidden(result)["stats"]
        self.assertEqual(hidden["top_chat"],
                         {"total": 12, "sent": 6, "received": 6})
        self.assertEqual(hidden["top_group"], {"total": 6})
        for key in ("totals", "daily_average", "concentration",
                    "group_overview", "writing", "busiest_day"):
            self.assertEqual(hidden[key], result[key], key)
        self.assertEqual(hidden["awards"]["early_bird_duo"],
                         {"percent": 50.0, "score": 2.0})
        self.assertEqual(hidden["reply"], {
            "kind": "fanned", "unanswered": 18, "turns": 60,
            "percent": 30.0, "average": 12.0})

    def test_every_card_has_a_headline_without_names(self):
        for result in (every_card(), every_card("three_am_bestie"),
                       sample_result(), stats.compute_stats([])):
            data = Page(render.render_html(2025, result)).data()
            copies = data["hidden"]["copy"]
            self.assertEqual(sorted(copies),
                             sorted(set(data["copy"]) - {"words"}))
            self.assertEqual(sorted(copies),
                             sorted(set(data["cards"]) - {"words"}))
            self.assert_nameless(copies)

    def test_a_chat_that_slowed_down(self):
        result = every_card()
        result["reply"] = {"kind": "reach_out", "name": "Sam",
                           "earlier": 90, "later": 3}
        data = self.hidden(result)
        self.assertEqual(data["stats"]["reply"],
                         {"kind": "reach_out", "earlier": 90, "later": 3})
        self.assertEqual(data["copy"]["reply"], {
            "headline": "Text this one more.",
            "teaser": "One chat has slowed down.",
            "verdict": "From 1 January to your newest message."})


class CommandLineTests(unittest.TestCase):
    """Run in-process so that the browser can be replaced."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = temp.name
        self.db = os.path.join(self.temp, "synthetic.db")
        self.contacts = os.path.join(self.temp, "AddressBook")
        self.out = os.path.join(self.temp, "new", "deeper", "my story #1.html")
        when = apple_date(2025, 4, 4, 12)
        fixtures.build_db(self.db, [
            dict(date=when, text="private walrus sentence", is_from_me=1),
            dict(date=when, text="private reply"),
        ])
        build_address_book(self.contacts, [
            dict(first="Zelda", phones=["+15555550100"])])

    def main(self, *args, opens=True):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("webbrowser.open", return_value=opens) as browser, \
                contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = wrapped.main(
                ["--year", "2025", "--db", self.db, "--contacts",
                 self.contacts] + list(args))
        return code, out.getvalue(), err.getvalue(), browser

    def read(self):
        with open(self.out, encoding="utf-8") as handle:
            return handle.read()

    def test_writes_and_opens(self):
        code, out, err, browser = self.main("--out", self.out)
        self.assertEqual((code, err), (0, ""))
        browser.assert_called_once_with(pathlib.Path(self.out).as_uri())
        self.assertIn("Story written to", out)
        html = self.read()
        self.assertIn("Zelda", html)
        self.assertNotIn("private walrus sentence", html)
        self.assertNotIn("private reply", html)

    def test_no_open(self):
        code, _, _, browser = self.main("--out", self.out, "--no-open")
        self.assertEqual(code, 0)
        browser.assert_not_called()
        self.assertTrue(os.path.exists(self.out))

    def test_no_browser(self):
        code, _, err, _ = self.main("--out", self.out, opens=False)
        self.assertEqual(code, 0)
        self.assertIn("Could not open a browser", err)

    def test_default_path_is_the_ignored_output_directory(self):
        root = os.path.dirname(os.path.abspath(wrapped.__file__))
        self.assertEqual(wrapped.DEFAULT_OUT,
                         os.path.join(root, "output", "wrapped.html"))
        # Redirected: tests never touch a real output file.
        with mock.patch.object(wrapped, "DEFAULT_OUT", self.out):
            code = self.main("--no-open")[0]
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(self.out))

    def test_unwritable_path(self):
        code, _, err, browser = self.main("--out", self.temp)
        self.assertEqual(code, 1)
        self.assertIn("Could not write the HTML file", err)
        browser.assert_not_called()

    def test_exclude(self):
        stats_path = os.path.join(self.temp, "stats.json")
        code, out, err, _ = self.main(
            "--out", self.out, "--no-open", "--json", stats_path,
            "--exclude", "zelda", "--exclude", "Nobody\x1b")
        self.assertEqual(code, 0)
        self.assertIn("--exclude Nobody  matched no 1-on-1 contact", err)
        self.assertNotIn("zelda", err)
        self.assertNotIn("Zelda", out + self.read())
        self.assertNotIn("5555550100", self.read())
        with open(stats_path, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["totals"]["total"], 0)
        self.assertEqual(Page(self.read()).data()["cards"], ["intro"])


if __name__ == "__main__":
    unittest.main()
