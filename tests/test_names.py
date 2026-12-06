import contextlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock

import wrapped
from imw import contacts, stats, textutil
from tests import fixtures
from tests.fixtures import apple_date, build_address_book
from tests.test_stats import PAT, Maker, named

DICTIONARY = frozenset("school squad climb family trip roommate party".split())


def said(*words, times=5):
    return " ".join(list(words) * times)


class TokenTests(unittest.TestCase):
    def test_symbols_and_camel_case(self):
        self.assertEqual(textutil.name_tokens("Zorp vonQuibblina™"),
                         {"zorp", "von", "quibblina", "vonquibblina"})

    def test_punctuation_digits_and_apostrophes(self):
        tokens = textutil.name_tokens("Jean-Luc O’Brien Sam's XMLName kai99🔥")
        self.assertLessEqual(
            {"jean", "luc", "jeanluc", "brien", "o'brien", "obrien", "sam",
             "xml", "name", "kai"}, tokens)
        self.assertFalse({"s", "o", "sam's", "99"} & tokens)

    def test_fancy_letters_and_nothing(self):
        self.assertEqual(textutil.name_tokens("𝓩𝓲𝓫𝓫𝓪 ✨"), {"zibba"})
        for empty in ("", None, "™ 🔥 123"):
            self.assertEqual(textutil.name_tokens(empty), set())


class FilterTests(unittest.TestCase):
    def setUp(self):
        self.names = textutil.NameFilter(
            {"quibblina", "zibba", "sam", "anna", "god", "josé", "o'brien"})

    def test_forms_of_a_name(self):
        for word in ("quibblina", "quibblinas", "quibblina's", "quibblinaaa",
                     "quibbblina", "quibblinaa", "zibbaa", "zibbaaaas",
                     "samm", "sammmm", "saaam", "annaaa", "jose", "josé",
                     "o'brien", "o'briens"):
            self.assertIn(word, self.names, word)

    def test_other_words_survive(self):
        for word in ("quib", "quibblin", "zba", "same", "sample", "ana",
                     "good", "banana", "brie"):
            self.assertNotIn(word, self.names, word)

    def test_empty(self):
        self.assertNotIn("anything", textutil.NameFilter())


class DictionaryTests(unittest.TestCase):
    def test_load_keeps_uncapitalized_words(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, "words")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("Zorp\nschool\nsquad\n")
            self.assertEqual(textutil.load_dictionary(path),
                             {"school", "squad"})
            self.assertIsNone(textutil.load_dictionary(path + ".missing"))
            open(path, "w").close()
            self.assertIsNone(textutil.load_dictionary(path))

    def test_plurals(self):
        for word in ("school", "schools", "parties"):
            self.assertTrue(textutil.is_ordinary(word, DICTIONARY), word)
        self.assertFalse(textutil.is_ordinary("quibblina", DICTIONARY))


class SignatureWordTests(unittest.TestCase):
    def words(self, messages, book, dictionary=DICTIONARY, **options):
        result = stats.compute_stats(
            messages, book, dictionary=dictionary, **options)
        return [row["word"] for row in result["top_words"]]

    def mine(self, text, group_name=None):
        msg = Maker()
        messages = [msg(me=True, text=text)]
        if group_name:
            messages.append(msg(group=1, name=group_name))
        return messages

    def test_every_part_of_every_contact_name(self):
        with tempfile.TemporaryDirectory() as temp:
            build_address_book(temp, [
                dict(first="Quentin", last="Okafor", nickname="Zippy",
                     phones=[PAT]),
                # Nobody messages them, and there is no number to match.
                dict(nickname="Zorp vonQuibblina™"),
                dict(organization="Pineapple Pizzeria", phones=["5550001111"]),
            ])
            book = contacts.load(temp)
        text = said("quentin", "okafor's", "zippyyy", "zorp", "quibblina",
                    "pineapple", "volcano")
        self.assertEqual(self.words(self.mine(text), book),
                         ["pineapple", "volcano"])

    def test_names_that_are_ordinary_words_still_count_for_contacts(self):
        self.assertEqual(
            self.words(self.mine(said("school", "volcano")),
                       named({PAT: "School"})), ["volcano"])

    def test_group_names_only_remove_words_outside_the_dictionary(self):
        text = said("school", "squad", "squads", "quibblina", "quibblinaaa")
        messages = self.mine(text, "Zorp vonQuibblina™ School Squad")
        self.assertEqual(self.words(messages, named({})),
                         ["school", "squad", "squads"])
        # Without a dictionary only contact names are used.
        self.assertEqual(
            self.words(messages, named({}), dictionary=None),
            ["quibblina", "quibblinaaa", "school", "squad", "squads"])

    def test_excluded_contacts_stay_out_of_the_words(self):
        self.assertEqual(
            self.words(self.mine(said("zelda", "volcano")),
                       named({PAT: "Zelda"}), exclude=["Zelda"]), [])
        msg = Maker()
        messages = [msg(group=1, me=True, text=said("zelda", "volcano"))]
        self.assertEqual(
            self.words(messages, named({PAT: "Zelda"}), exclude=["Zelda"]),
            ["volcano"])


class CommandLineTests(unittest.TestCase):
    def run_main(self, dictionary):
        with tempfile.TemporaryDirectory() as temp:
            database = os.path.join(temp, "synthetic.db")
            book = os.path.join(temp, "AddressBook")
            output = os.path.join(temp, "stats.json")
            fixtures.build_db(database, [dict(
                date=apple_date(2025, 4, 4, 12), is_from_me=1,
                text=said("zelda", "synthetic", "quibblina", "volcano"))])
            with contextlib.closing(sqlite3.connect(database)) as conn:
                conn.execute("INSERT INTO chat VALUES (3, 'c', 'Quibblina', 43)")
                conn.execute("INSERT INTO message (date, text, handle_id) "
                             "VALUES (?, 'x', 1)",
                             (apple_date(2025, 4, 5),))
                conn.execute("INSERT INTO chat_message_join VALUES (3, 2)")
                conn.commit()
            build_address_book(book, [
                dict(first="Zelda", phones=["+15555550100"])])
            out = io.StringIO()
            with mock.patch.object(textutil, "load_dictionary",
                                   return_value=dictionary), \
                    contextlib.redirect_stdout(out):
                code = wrapped.main([
                    "--year", "2025", "--db", database, "--contacts", book,
                    "--json", output, "--no-open",
                    "--out", os.path.join(temp, "story.html")])
            self.assertEqual(code, 0)
            with open(output, encoding="utf-8") as handle:
                words = [r["word"] for r in json.load(handle)["top_words"]]
        return words, out.getvalue()

    def test_dictionary_is_used(self):
        words, out = self.run_main(DICTIONARY)
        self.assertEqual(words, ["synthetic", "volcano"])
        self.assertNotIn("No system dictionary", out)

    def test_missing_dictionary_is_reported(self):
        words, out = self.run_main(None)
        self.assertEqual(words, ["quibblina", "synthetic", "volcano"])
        self.assertIn("No system dictionary", out)


if __name__ == "__main__":
    unittest.main()
