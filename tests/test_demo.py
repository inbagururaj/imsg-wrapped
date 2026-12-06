"""--demo: invented data only."""
import contextlib
import io
import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import wrapped
from imw import contacts, db, demo, permissions, render, stats
from tests.test_render import ALL_CARDS, Page


class DataTests(unittest.TestCase):
    def test_a_year_always_tells_the_same_story(self):
        first, second = demo.generate(2025), demo.generate(2025)
        self.assertEqual(first[0], second[0])
        self.assertEqual({m.date.year for m in first[0]}, {2025})

    def test_numbers_are_fictional(self):
        for message in demo.generate(2025)[0]:
            for handle in (message.handle_id,) + message.chat_participants:
                if handle is not None:
                    self.assertRegex(handle, r"^\+155555501\d\d$")

    def test_every_card_has_something_to_show(self):
        for year in (2001, 2024, 2025, 2026):
            with self.subTest(year):
                messages, book = demo.generate(year)
                result = stats.compute_stats(messages, book)
                cards = render.card_ids(result)
                timing = {"early_bird", "three_am"}
                self.assertEqual(len(timing & set(cards)), 1)
                self.assertEqual(set(ALL_CARDS) - set(cards) - timing, set())
                self.assertEqual(len(result["top_contacts"]), 5)
                self.assertEqual(len(result["top_groups"]), 5)
                self.assertEqual(result["reply"]["kind"], "fanning")
                self.assertEqual(result["busiest_day"]["date"],
                                 "%d-06-14" % year)


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = os.path.join(temp.name, "demo.html")

    def main(self, *args):
        """Run with every way to real data, or to a person, made to fail."""
        forbidden = AssertionError("a demo must not do this")
        out, err = io.StringIO(), io.StringIO()
        patches = [mock.patch.object(target, name, side_effect=forbidden)
                   for target, name in (
                       (permissions, "ensure_access"), (permissions, "probe"),
                       (permissions, "_try_read"), (db, "open_copy"),
                       (db, "sqlite_copy"), (contacts, "load"))]
        patches.append(mock.patch("webbrowser.open", side_effect=forbidden))
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = wrapped.main(["--demo"] + list(args))
        return code, out.getvalue(), err.getvalue()

    def data(self):
        with open(self.out, encoding="utf-8") as handle:
            return Page(handle.read()).data()

    def test_writes_a_story_for_last_year(self):
        code, out, err = self.main("--out", self.out, "--no-open")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("invented", out)
        self.assertEqual(self.data()["year"], datetime.now().year - 1)

    def test_its_own_default_file(self):
        self.assertNotEqual(wrapped.DEMO_OUT, wrapped.DEFAULT_OUT)
        with mock.patch.object(wrapped, "DEMO_OUT", self.out):
            self.assertEqual(self.main("--year", "2025", "--no-open")[0], 0)
        self.assertEqual(self.data()["year"], 2025)

    def test_non_interactive(self):
        self.assertEqual(self.main("--non-interactive", "--out", self.out),
                         (0, "", ""))
        self.assertTrue(os.path.exists(self.out))

    def test_refuses_other_data(self):
        for flag in ("--db", "--contacts"):
            with self.subTest(flag), self.assertRaises(SystemExit) as caught:
                self.main(flag, self.out, "--out", self.out)
            self.assertEqual(caught.exception.code, 2)
        self.assertFalse(os.path.exists(self.out))


if __name__ == "__main__":
    unittest.main()
