import contextlib
import json
import os
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import wrapped
from imw import classify, db, render, stats, textutil
from imw.contacts import Contacts, handle_key
from imw.db import Message
from tests import fixtures
from tests.fixtures import apple_date, build_address_book

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PAT = "+15555550001"
PAT_EMAIL = "pat@example.com"
SAM = "+15555550002"
STRANGER = "+15555550099"
TOLL_FREE = "+18005550123"
SHORT = "555123"

START = datetime(2025, 3, 10, 12, 0, tzinfo=timezone.utc)


def named(mapping):
    return Contacts({handle_key(h): n for h, n in mapping.items()}, 1)


def book():
    return named({PAT: "Pat", PAT_EMAIL: "Pat", SAM: "Sam"})


class Maker:
    """Builds synthetic Message objects with increasing rowids."""

    def __init__(self):
        self.rowid = 0

    def __call__(self, when=START, text=None, me=False, handle=PAT,
                 group=None, members=(), name=None, tapback=0, emoji=None,
                 target=None):
        self.rowid += 1
        if group is None:
            chat_id = sum(map(ord, handle or "")) + len(handle or "") * 10000
            identifier, participants = handle, (handle,) if handle else ()
        else:
            chat_id, identifier = group, "chat%d" % group
            participants = tuple(members)
        return Message(
            rowid=self.rowid, date=when, is_from_me=me, text=text,
            # Like the real database, sent 1-on-1 rows carry no handle.
            handle_id=None if me else handle, chat_id=chat_id,
            chat_identifier=identifier, chat_display_name=name,
            is_group=group is not None, associated_message_type=tapback,
            associated_message_emoji=emoji, guid="G%d" % self.rowid,
            associated_message_guid=target, chat_participants=participants)


class StatsCase(unittest.TestCase):
    def setUp(self):
        self.msg = Maker()

    def chat(self, handle, count, start=START, step=timedelta(minutes=1),
             me_every=2):
        """count messages with handle; every me_every-th one is mine."""
        return [self.msg(start + step * i, handle=handle,
                         me=bool(me_every) and i % me_every == 0)
                for i in range(count)]

    def run_stats(self, messages, contacts=None, **options):
        result = stats.compute_stats(
            messages, contacts if contacts is not None else book(), **options)
        json.dumps(result)  # must always be serializable
        return result


class TotalsTests(StatsCase):
    def test_tapbacks_never_count_as_messages(self):
        result = self.run_stats([
            self.msg(me=True), self.msg(), self.msg(group=7),
            self.msg(me=True, tapback=2000), self.msg(tapback=3000),
            self.msg(group=8, tapback=2001),
        ])
        self.assertEqual(result["totals"],
                         {"total": 3, "sent": 1, "received": 2})
        self.assertEqual(result["top_contacts"][0]["total"], 2)
        self.assertEqual([g["total"] for g in result["top_groups"]], [1])
        self.assertEqual(result["busiest_day"]["count"], 3)
        self.assertEqual(result["initiator"]["conversations"], 1)


class ContactRankingTests(StatsCase):
    def test_merges_handles_and_keeps_unresolved_separate(self):
        messages = (self.chat(PAT, 3) + self.chat(PAT_EMAIL, 3)
                    + self.chat(STRANGER, 4) + self.chat(TOLL_FREE, 2))
        top = self.run_stats(messages)["top_contacts"]
        self.assertEqual(
            [(r["name"], r["total"], r["kind"]) for r in top],
            [("Pat", 6, "contact"), (STRANGER, 4, "unsaved"),
             (TOLL_FREE, 2, "unsaved")])
        self.assertEqual((top[0]["sent"], top[0]["received"]), (4, 2))

    def test_merges_chats_of_one_handle_and_email_case(self):
        first = self.msg(me=True, handle="Mixed@Example.com")
        second = self.msg(handle="mixed@example.com")
        second.chat_id += 1
        top = self.run_stats([first, second])["top_contacts"]
        self.assertEqual([(r["name"], r["total"]) for r in top],
                         [("mixed@example.com", 2)])

    def test_top_five_and_deterministic_ties(self):
        handles = ["+1555555010%d" % n for n in range(7)]
        names = dict(zip(handles, "Gil Fay eve Dee Cat Bob Abe".split()))
        messages = [m for h in handles for m in self.chat(h, 2)]
        messages += [self.msg(group=g, me=True) for g in (9, 3, 5)]
        expected = self.run_stats(messages, named(names))
        self.assertEqual([r["name"] for r in expected["top_contacts"]],
                         ["Abe", "Bob", "Cat", "Dee", "eve"])
        for seed in range(5):
            shuffled = list(messages)
            random.Random(seed).shuffle(shuffled)
            self.assertEqual(self.run_stats(shuffled, named(names)), expected)

    def test_counterpart_fallbacks(self):
        message = self.msg()
        message.chat_participants = ()
        self.assertEqual(classify.counterpart(message), PAT)
        message.chat_identifier = None
        self.assertEqual(classify.counterpart(message), PAT)
        message.handle_id = None
        self.assertIsNone(classify.counterpart(message))
        result = self.run_stats([message])
        self.assertEqual(result["totals"]["total"], 1)
        self.assertEqual(result["top_contacts"], [])
        self.assertEqual(result["coverage"]["percent"], 0.0)


class GroupTests(StatsCase):
    def labels(self, messages):
        return [g["label"] for g in self.run_stats(messages)["top_groups"]]

    def test_display_name_wins(self):
        self.assertEqual(
            self.labels([self.msg(group=1, name="Trip", members=(PAT, SAM))]),
            ["Trip"])

    def test_participant_label(self):
        members = (STRANGER, SAM, PAT, PAT_EMAIL)
        self.assertEqual(
            self.labels([self.msg(group=1, name="  ", members=members)]),
            ["Pat, Sam, " + STRANGER])
        members += ("+15555550098", "+15555550097")
        self.assertEqual(
            self.labels([self.msg(group=1, members=members)]),
            ["Pat, Sam, +15555550097 +2"])

    def test_without_participant_table(self):
        self.assertEqual(
            self.labels([self.msg(group=1, handle=SAM),
                         self.msg(group=1, me=True)]), ["Sam"])
        self.assertEqual(self.labels([self.msg(group=2, me=True)]),
                         ["Unnamed group"])

    def test_top_five_by_total(self):
        messages = []
        for group in range(1, 8):
            messages += [self.msg(group=group, name="G%d" % group,
                                  me=i % 2 == 0)
                         for i in range(8 - group if group < 6 else 1)]
        result = self.run_stats(messages)
        self.assertEqual([g["label"] for g in result["top_groups"]],
                         ["G1", "G2", "G3", "G4", "G5"])
        self.assertEqual(result["top_groups"][0],
                         {"label": "G1", "total": 7, "sent": 4, "received": 3})
        self.assertEqual(result["top_contacts"], [])


class EmojiExtractionTests(unittest.TestCase):
    def check(self, text, *expected):
        self.assertEqual(textutil.extract_emojis(text), list(expected))

    def test_zwj_flags_and_keycaps(self):
        self.check("a👨‍👩‍👧‍👦b", "👨‍👩‍👧‍👦")
        self.check("🏳️‍🌈❤️‍🔥", "🏳️‍🌈", "❤️‍🔥")
        self.check("🇮🇳🇺🇸", "🇮🇳", "🇺🇸")
        self.check("🇮 alone")
        england = "\U0001f3f4" + "".join(
            chr(0xE0000 + ord(c)) for c in "gbeng") + "\U000e007f"
        self.check(england, england)
        self.check("1️⃣ #️⃣ *️⃣ 2⃣", "1️⃣", "#️⃣", "*️⃣", "2️⃣")

    def test_variation_selectors(self):
        self.check("❤ ❤️", "❤️", "❤️")
        self.check("\U0001f3f3‍\U0001f308", "🏳️‍🌈")
        self.check("😂️", "😂")
        self.check("❤︎")  # explicitly text style

    def test_skin_tones_merge_into_base(self):
        self.check("👍👍🏻👍🏿", "👍", "👍", "👍")
        self.check("☝🏽", "☝️")
        self.check("🏃🏾‍♀️", "🏃‍♀️")
        self.check("🧑🏽‍🤝‍🧑🏿", "🧑‍🤝‍🧑")
        self.check("\U0001faf1\U0001f3fb‍\U0001faf2\U0001f3ff", "🤝")
        self.check("\U0001f3fd")

    def test_plain_characters_are_not_emojis(self):
        self.check("0123456789 # * © ® ™ → – … ‍ ️ abc ！ 中")
        self.check("©️", "©️")
        self.check("‼️", "‼️")


class TopEmojiTests(StatsCase):
    def emojis(self, messages):
        return {r["emoji"]: r["count"]
                for r in self.run_stats(messages)["top_emojis"]}

    def tap(self, kind, target="p:0/A", me=True, **options):
        return self.msg(tapback=kind, target=target, me=me, **options)

    def test_every_tapback_type(self):
        result = [self.msg(me=True)]
        for kind, count in zip(range(2000, 2006), (6, 5, 4, 3, 2, 1)):
            result += [self.tap(kind, "p:0/%d" % i) for i in range(count)]
        self.assertEqual(self.emojis(result),
                         {"❤️": 6, "👍": 5, "👎": 4, "😂": 3, "‼️": 2})
        self.assertEqual(self.emojis([self.msg(me=True), self.tap(2005)]),
                         {"❓": 1})

    def test_custom_sticker_and_others_tapbacks(self):
        self.assertEqual(self.emojis([
            self.msg(me=True, text="👍🏾"),
            self.tap(2006, emoji="👍🏻"),
            self.tap(2006, emoji="🔥"),
            self.tap(2006, emoji=None),
            self.tap(2007, emoji="🧊"),
            self.tap(2000, me=False),
            self.msg(text="🙃"),
        ]), {"👍": 2, "🔥": 1})

    def test_removal_cancels_matching_tapback(self):
        base = [self.msg(me=True)]
        self.assertEqual(self.emojis(base + [
            self.tap(2000), self.tap(3000)]), {})
        self.assertEqual(self.emojis(base + [
            self.tap(2000), self.tap(3000), self.tap(2000)]), {"❤️": 1})
        # Another target, another type, someone else, or before the add.
        self.assertEqual(self.emojis(base + [
            self.tap(3003), self.tap(2003),
            self.tap(2000), self.tap(3000, "p:1/A"), self.tap(3001),
            self.tap(3000, me=False)]), {"❤️": 1, "😂": 1})

    def test_removal_of_custom_tapback_matches_emoji(self):
        self.assertEqual(self.emojis([
            self.msg(me=True),
            self.tap(2006, emoji="🔥"), self.tap(2006, emoji="🎉"),
            self.tap(3006, emoji="🔥")]), {"🎉": 1})
        self.assertEqual(self.emojis([
            self.msg(me=True),
            self.tap(2006, emoji="🔥"), self.tap(3006)]), {})

    def test_removal_applies_in_time_order_not_input_order(self):
        add = self.msg(START, tapback=2000, target="x", me=True)
        remove = self.msg(START + timedelta(1), tapback=3000, target="x",
                          me=True)
        self.assertEqual(self.emojis([remove, add, self.msg(me=True)]), {})

    def test_sent_text_only_top_five_and_ties(self):
        self.assertEqual(
            [r["emoji"] for r in self.run_stats([
                self.msg(me=True, text="🥝🍇🍉🍊🍋🍌🍌"),
                self.msg(text="🍍🍍🍍🍍")])["top_emojis"]],
            ["🍌", "🍇", "🍉", "🍊", "🍋"])

    def test_tapback_fallback_text_is_ignored(self):
        self.assertEqual(self.emojis([
            self.msg(me=True, text="Loved “pizza 🍕”"),
            self.msg(me=True, text="Reacted 🎉 to “news”")]), {})


class WordTests(StatsCase):
    def check(self, text, *expected):
        self.assertEqual(textutil.extract_words(text), list(expected))

    def test_case_apostrophes_and_length(self):
        self.check("PIZZA Pizza! go ox cat", "pizza", "pizza", "cat")
        self.check("rock’n’roll ‘quoted’ y’know", "rock'n'roll", "quoted",
                   "y'know")
        self.check("Maria’s maria's", "maria", "maria")

    def test_stop_words_with_and_without_apostrophes(self):
        self.check("the and don't don’t dont I'm im you've youve they're "
                   "theyre can't cant it's we'll shouldn't shouldnt")

    def test_fillers_and_elongations(self):
        self.check("lol LOLLL loool lolol lmao lmaooo lmfao yeah yeahhh yea "
                   "ok okkk okay okayyy bro brooo like likeee idk gonna haha "
                   "hahahaha ahahah haah hehe ummm sooo theee omggg bruhhh")

    def test_real_words_survive(self):
        self.check("god book hat sheep heat", "god", "book", "hat", "sheep",
                   "heat")

    def test_generic_words(self):
        self.check("gna gonna wanna gotta tryna wait need good think "
                   "Goood waaait needddd thinkkk")

    def test_urls_emails_numbers_and_attachments(self):
        self.check("visit https://example.org/secretpath?q=1 www.hidden.net "
                   "example.com/page mail someone@example.com 12345 "
                   "555-0100 4pm mp3 3rd IMG_1234.HEIC photo.jpg "
                   "<attached: 0001-thing> [image] attachment attachments "
                   "￼ banana", "visit", "mail", "banana")

    def test_tapback_fallback_text(self):
        for text in ("Loved “mango party”", "Liked \"mango\"",
                     "Disliked “two\nlines”", "Laughed at an image",
                     "Emphasized “mango”", "Questioned “mango”",
                     "Reacted 🥭 to “mango”", "Removed a heart from “mango”",
                     "Loved an attachment"):
            with self.subTest(text=text):
                self.check(text)
        self.check("Loved that mango", "loved", "mango")

    def test_other_scripts_and_empty(self):
        self.check("नमस्ते café", "नमस्ते", "café")
        self.check("")
        self.check(None)

    def words(self, messages):
        return [(r["word"], r["count"])
                for r in self.run_stats(messages)["top_words"]]

    def test_top_words_from_sent_text_only(self):
        self.assertEqual(self.words([
            self.msg(me=True, text="mango " * 6),
            self.msg(text="received " * 9),
            self.msg(me=True, tapback=2000, text="Loved “tapback”"),
        ]), [("mango", 6)])

    def test_minimum_uses(self):
        self.assertEqual(self.words([
            self.msg(me=True, text="walrus " * 5 + "penguin " * 4)]),
            [("walrus", 5)])

    def test_ranked_purely_by_count_then_alphabetically(self):
        text = ("fig " * 9 + "extraordinarily " * 5 + "elephant " * 5
                + "mango " * 6 + "kiwi " * 7 + "apple " * 5)
        self.assertEqual(
            self.words([self.msg(me=True, text=text)]),
            [("fig", 9), ("kiwi", 7), ("mango", 6), ("apple", 5),
             ("elephant", 5)])


class AwardTests(StatsCase):
    def block(self, handle, total, inside, hour=6):
        """total messages with handle, `inside` of them at the given hour."""
        return [self.msg(
            START.replace(hour=hour if i < inside else 14)
            + timedelta(days=i % 200), handle=handle, me=i % 2 == 0)
            for i in range(total)]

    def awards(self, messages):
        return self.run_stats(messages)["awards"]

    def test_winner_with_percentage_and_score(self):
        awards = self.awards(self.block(PAT, 100, 20) + self.block(SAM, 100, 0))
        # p = 0.1, so z = (20 - 10) / sqrt(100 * 0.1 * 0.9)
        self.assertEqual(awards["early_bird_duo"], {
            "name": "Pat", "percent": 20.0, "score": 2.0, "z": 3.33})
        self.assertIsNone(awards["three_am_bestie"])

    def test_thresholds(self):
        other = self.block(SAM, 300, 0)
        self.assertIsNone(
            self.awards(self.block(PAT, 99, 50) + other)["early_bird_duo"])
        self.assertIsNone(
            self.awards(self.block(PAT, 100, 19) + other)["early_bird_duo"])
        self.assertIsNotNone(
            self.awards(self.block(PAT, 100, 20) + other)["early_bird_duo"])

    def test_score_must_exceed_one(self):
        self.assertIsNone(
            self.awards(self.block(PAT, 100, 30))["early_bird_duo"])
        self.assertIsNone(self.awards(
            self.block(PAT, 100, 30) + self.block(SAM, 200, 60)
        )["early_bird_duo"])

    def test_highest_score_wins_and_tie_is_deterministic(self):
        messages = (self.block(PAT, 100, 40) + self.block(SAM, 100, 60)
                    + self.block(STRANGER, 200, 0))
        self.assertEqual(self.awards(messages)["early_bird_duo"]["name"], "Sam")
        tie = (self.block(SAM, 100, 40) + self.block(PAT, 100, 40)
               + self.block(STRANGER, 200, 0))
        self.assertEqual(self.awards(tie)["early_bird_duo"]["name"], "Pat")

    def test_window_edges(self):
        other = self.block(SAM, 300, 0)
        for hour, minute, early, night in (
                (4, 59, False, False), (5, 0, True, False),
                (9, 59, True, False), (10, 0, False, False),
                (0, 0, False, True), (3, 59, False, True),
                (4, 0, False, False), (23, 59, False, False)):
            with self.subTest(hour=hour, minute=minute):
                mine = self.block(PAT, 100, 100, hour)
                for message in mine:
                    message.date = message.date.replace(minute=minute)
                awards = self.awards(mine + other)
                self.assertEqual(awards["early_bird_duo"] is not None, early)
                self.assertEqual(awards["three_am_bestie"] is not None, night)

    def test_merged_handles_reach_threshold_and_groups_ignored(self):
        messages = (self.block(PAT, 50, 10, 2) + self.block(PAT_EMAIL, 50, 10, 2)
                    + self.block(SAM, 100, 0))
        messages += [self.msg(START.replace(hour=2), group=1)
                     for _ in range(500)]
        self.assertEqual(self.awards(messages)["three_am_bestie"], {
            "name": "Pat", "percent": 20.0, "score": 2.0, "z": 3.33})


    def test_the_highest_z_wins_not_the_highest_share(self):
        # Pat: 30 of 100 (4.0 times the usual share, z 8.6). Sam: 200 of 1000
        # (2.7 times, z 15.2).
        messages = (self.block(PAT, 100, 30) + self.block(SAM, 1000, 200)
                    + self.block(STRANGER, 2000, 0))
        winner = self.awards(messages)["early_bird_duo"]
        self.assertEqual(winner["name"], "Sam")
        p = 230 / 3100
        self.assertAlmostEqual(
            winner["z"], (200 - 1000 * p) / (1000 * p * (1 - p)) ** .5,
            places=2)
        self.assertLess(winner["score"], 3)

    def test_one_card_for_the_window_with_the_higher_z(self):
        base = self.block(STRANGER, 2000, 0)
        for early, night, expected in (
                (60, 30, "early_bird_duo"), (30, 60, "three_am_bestie"),
                (40, 40, "early_bird_duo"),  # an exact tie
                (40, 0, "early_bird_duo"), (0, 40, "three_am_bestie"),
                (0, 0, None)):
            with self.subTest(early=early, night=night):
                messages = (self.block(PAT, 100, early, 6)
                            + self.block(SAM, 100, night, 2) + base)
                random.Random(early + night).shuffle(messages)
                result = self.run_stats(messages)
                self.assertEqual(result["timing_award"], expected)
                self.assertEqual(
                    [c for c in render.card_ids(result)
                     if c in ("early_bird", "three_am")],
                    {"early_bird_duo": ["early_bird"],
                     "three_am_bestie": ["three_am"], None: []}[expected])

    def test_every_message_in_the_window(self):
        result = self.run_stats(self.block(PAT, 100, 100))
        self.assertIsNone(result["timing_award"])


class ConcentrationTests(StatsCase):
    def test_shares_of_the_top_one_and_five(self):
        messages = []
        for n, count in enumerate((40, 20, 10, 10, 10, 6, 4)):
            messages += self.chat("+1555555010%d" % n, count)
        messages += [self.msg(group=1) for _ in range(50)]  # take no part
        self.assertEqual(self.run_stats(messages)["concentration"], {
            "people_texted": 7, "top1_percent": 40.0, "top5_percent": 90.0})

    def test_merged_handles_are_one_person(self):
        messages = (self.chat(PAT, 3) + self.chat(PAT_EMAIL, 3)
                    + self.chat(SAM, 2))
        self.assertEqual(self.run_stats(messages)["concentration"], {
            "people_texted": 2, "top1_percent": 75.0, "top5_percent": 100.0})

    def test_texted_means_i_sent_something(self):
        messages = self.chat(PAT, 4) + self.chat(SAM, 4, me_every=0)
        messages.append(self.msg(handle=SAM, me=True, tapback=2000))
        self.assertEqual(
            self.run_stats(messages)["concentration"]["people_texted"], 1)

    def test_nobody(self):
        self.assertEqual(
            self.run_stats([self.msg(group=1)])["concentration"],
            {"people_texted": 0, "top1_percent": None, "top5_percent": None})


class GroupOverviewTests(StatsCase):
    def test_share_active_groups_and_my_part_of_the_top_one(self):
        messages = [self.msg(group=1, me=i % 4 == 0) for i in range(20)]
        for group in range(2, 8):  # more than the five that are listed
            messages.append(self.msg(group=group))
        messages += self.chat(PAT, 14)
        messages.append(self.msg(group=9, tapback=2000))  # not a message
        self.assertEqual(self.run_stats(messages)["group_overview"], {
            "percent": 65.0, "active": 7, "top_my_percent": 25.0})

    def test_no_groups(self):
        self.assertEqual(self.run_stats(self.chat(PAT, 2))["group_overview"],
                         {"percent": 0.0, "active": 0, "top_my_percent": None})


class DailyAverageTests(StatsCase):
    def average(self, messages, **options):
        return self.run_stats(messages, **options)["daily_average"]

    def test_days_from_new_year_to_the_newest_message(self):
        # START is 10 March 2025, the 69th day of the year.
        self.assertEqual(self.average(self.chat(PAT, 138)), 2.0)
        later = [self.msg(START.replace(month=12, day=31), group=1)]
        self.assertEqual(self.average(self.chat(PAT, 729) + later), 2.0)

    def test_the_newest_message_counts_even_if_left_out(self):
        later = [self.msg(START.replace(month=12, day=31), handle=SHORT)]
        self.assertEqual(self.average(self.chat(PAT, 73) + later), .2)

    def test_a_little_is_not_nothing(self):
        self.assertGreater(
            self.average([self.msg(START.replace(month=12, day=31))]), 0)

    def test_no_messages(self):
        self.assertIsNone(self.average([self.msg(tapback=2000)]))


class WritingTests(StatsCase):
    def writing(self, messages):
        return self.run_stats(messages)["writing"]

    def sent(self, *texts):
        return self.writing([self.msg(me=True, text=t) for t in texts])

    def test_words_per_sent_message(self):
        found = self.sent("one two three four", "the a I", "ok!! 😂 -- 42")
        self.assertEqual(found["words_per_message"], 3.0)  # 4, 3 and 2

    def test_only_messages_of_mine_with_text(self):
        found = self.writing([
            self.msg(me=True, text="\ufffc two words"),
            self.msg(me=True, text="\ufffc"),  # a bare photo
            self.msg(me=True, text=None),
            self.msg(me=True, text="Loved \u201csomething long 😂\u201d"),
            self.msg(text="not mine at all 😂")])
        self.assertEqual(
            (found["words_per_message"], found["emoji_percent"]), (2.0, 0.0))

    def test_messages_with_emoji_count_once_each(self):
        found = self.sent("😂😂😂", "yes 👍 no 👎", "plain", "❤")
        self.assertEqual(found["emoji_percent"], 75.0)
        self.assertEqual(found["words_per_message"], .8)

    def test_percent_of_sent_messages_with_an_emoji(self):
        self.assertEqual(self.sent("😂", "a", "b")["emoji_percent"], 33.3)
        self.assertEqual(self.sent("plain")["emoji_percent"], 0.0)

    def test_most_active_hour_of_my_messages(self):
        def at(hour, **options):
            return self.msg(START.replace(hour=hour), **options)
        messages = [at(21, me=True, text="a"), at(21, me=True, text=None),
                    at(8, me=True, text="b")]
        # Theirs, my Tapbacks and Tapbacks sent as text do not count.
        messages += [at(3) for _ in range(5)]
        messages += [at(4, me=True, tapback=2000) for _ in range(5)]
        messages += [at(5, me=True, text="Loved \u201cx\u201d")
                     for _ in range(5)]
        self.assertEqual(self.writing(messages)["active_hour"], 21)

    def test_a_tie_goes_to_the_earliest_hour(self):
        messages = [self.msg(START.replace(hour=h), me=True) for h in (17, 0)]
        self.assertEqual(self.writing(messages)["active_hour"], 0)

    def test_nothing_sent(self):
        self.assertEqual(self.writing([self.msg(text="hello")]), {
            "words_per_message": None, "emoji_percent": None,
            "active_hour": None})


class InitiatorTests(StatsCase):
    def test_six_hour_boundary(self):
        gap = timedelta(hours=6)
        second = timedelta(seconds=1)
        times = [START, START + gap - second]
        times.append(times[-1] + gap)           # new, mine
        times.append(times[-1] + gap - second)  # same
        times.append(times[-1] + gap + second)  # new, theirs
        mine = [False, True, True, False, False]
        result = self.run_stats(
            [self.msg(t, me=m) for t, m in zip(times, mine)])["initiator"]
        self.assertEqual(
            (result["conversations"], result["started_by_me"],
             result["my_percent"]), (3, 1, 33.3))

    def test_gap_is_since_previous_message_and_tapbacks_ignored(self):
        hours = timedelta(hours=1)
        chain = [self.msg(START + 5 * i * hours, me=True) for i in range(4)]
        chain.append(self.msg(START + 20 * hours, tapback=2000, me=True))
        chain.append(self.msg(START + 22 * hours))
        result = self.run_stats(chain)["initiator"]
        self.assertEqual((result["conversations"], result["started_by_me"]),
                         (2, 1))

    def test_merged_timeline_and_per_contact(self):
        result = self.run_stats([
            self.msg(START, handle=PAT, me=True),
            self.msg(START + timedelta(hours=1), handle=PAT_EMAIL),
            self.msg(START, handle=SAM),
        ])["initiator"]
        self.assertEqual(result["my_percent"], 50.0)
        self.assertEqual(
            [(r["name"], r["conversations"], r["my_percent"])
             for r in result["top_contacts"]],
            [("Pat", 1, 100.0), ("Sam", 1, 0.0)])


class DayAndCoverageTests(StatsCase):
    def test_busiest_day_tie_goes_to_earliest(self):
        days = [datetime(2025, 5, d, 12, tzinfo=timezone.utc)
                for d in (9, 2, 2, 9, 5)]
        self.assertEqual(
            self.run_stats([self.msg(d) for d in days])["busiest_day"],
            {"date": "2025-05-02", "count": 2})

    def test_coverage(self):
        result = self.run_stats(
            self.chat(PAT, 3) + self.chat(STRANGER, 1)
            + [self.msg(group=1) for _ in range(9)])
        self.assertEqual(result["coverage"], {
            "percent": 75.0, "top_contacts_resolved": 1,
            "top_contacts_count": 2})


class EmptyTests(StatsCase):
    def test_empty_year(self):
        for messages in ([], [self.msg(tapback=2000, me=True)]):
            result = self.run_stats(messages)
            self.assertEqual(result["totals"],
                             {"total": 0, "sent": 0, "received": 0})
            for key in ("top_contacts", "top_groups", "top_words"):
                self.assertEqual(result[key], [])
            self.assertEqual(result["awards"], {
                "early_bird_duo": None, "three_am_bestie": None})
            self.assertIsNone(result["busiest_day"])
            self.assertIsNone(result["coverage"]["percent"])
            self.assertIsNone(result["initiator"]["my_percent"])
            self.assertIsNone(result["daily_average"])
            self.assertEqual(result["concentration"]["people_texted"], 0)
            self.assertEqual(result["group_overview"]["active"], 0)
            self.assertIsNone(result["writing"]["active_hour"])
            self.assertIn("(none)", wrapped.format_stats(2025, result))

    def test_no_contacts_argument(self):
        self.assertEqual(stats.compute_stats([])["totals"]["total"], 0)


class ClassifyRuleTests(unittest.TestCase):
    def check(self, expected, handle, name=None, replied=True):
        self.assertEqual(classify.classify(handle, name, replied), expected,
                         handle)

    def test_rule_a_short_codes(self):
        for handle in ("555", "55512", "555123", "+555123", "555-123"):
            self.check("automated", handle)
            self.check("automated", handle, name="Saved")
        for handle in ("26", "5551234", "5550100"):
            self.check("unsaved", handle)

    def test_rule_b_sender_ids(self):
        for handle in ("AMAZON", "AB-SHOP12", "urn:biz:1234-abcd",
                       "URN:BIZ:5555550100"):
            self.check("automated", handle)
            self.check("automated", handle, name="Saved")

    def test_rule_c_no_reply_addresses(self):
        for local in ("no-reply", "noreply", "No_Reply", "do-not-reply",
                      "donotreply", "alerts", "alert", "security-alerts",
                      "accountalerts", "notifications", "notification",
                      "billing.noreply", "notify"):
            handle = local + "@example.com"
            self.check("automated", handle)
            self.check("contact", handle, name="Saved")
        for local in ("pat", "alertson.bob", "reply", "noor"):
            self.check("unsaved", local + "@example.com")

    def test_rule_d_never_replied(self):
        for handle in (STRANGER, TOLL_FREE, "who@example.com"):
            self.check("automated", handle, replied=False)
            self.check("unsaved", handle, replied=True)
            self.check("contact", handle, name="Saved", replied=False)


class ClassificationStatsTests(StatsCase):
    def test_saved_short_code_is_excluded_everywhere(self):
        contacts = named({SHORT: "Saved Bank", PAT: "Pat"})
        night = datetime(2025, 8, 1, 2, tzinfo=timezone.utc)
        messages = [self.msg(night, handle=SHORT, me=i % 2 == 0,
                             text="STOP 🛑") for i in range(200)]
        messages.append(self.msg(night, handle=SHORT, me=True, tapback=2001))
        messages += self.chat(PAT, 2)
        result = self.run_stats(messages, contacts)
        self.assertEqual(result["totals"]["total"], 2)
        self.assertEqual([r["name"] for r in result["top_contacts"]], ["Pat"])
        self.assertEqual(result["top_emojis"], [])
        self.assertEqual(result["top_words"], [])
        self.assertIsNone(result["awards"]["three_am_bestie"])
        self.assertEqual(result["initiator"]["conversations"], 1)
        self.assertEqual(result["busiest_day"]["date"], "2025-03-10")
        self.assertEqual(result["coverage"]["percent"], 100.0)
        self.assertEqual(result["senders"]["automated"],
                         {"senders": 1, "messages": 200, "excluded": True})

    def test_unsaved_person_i_replied_to_is_included(self):
        result = self.run_stats(self.chat(STRANGER, 4) + self.chat(PAT, 1))
        self.assertEqual(result["totals"]["total"], 5)
        self.assertEqual(result["top_contacts"][0]["name"], STRANGER)
        self.assertEqual(result["senders"]["unsaved"],
                         {"senders": 1, "messages": 4})
        self.assertEqual(result["coverage"], {
            "percent": 20.0, "top_contacts_resolved": 1,
            "top_contacts_count": 2})

    def test_never_replied_number_and_tapback_reply(self):
        messages = self.chat(STRANGER, 3, me_every=0)
        messages.append(self.msg(handle=STRANGER, me=True, tapback=2000))
        # Writing to them in a group is not a reply to their 1-on-1 chat.
        messages.append(self.msg(group=1, me=True, members=(STRANGER,)))
        messages += self.chat(PAT, 2, me_every=0)  # saved, so still counted
        result = self.run_stats(messages)
        self.assertEqual(result["totals"],
                         {"total": 3, "sent": 1, "received": 2})
        self.assertEqual(result["top_emojis"], [])
        self.assertEqual(result["senders"]["automated"]["senders"], 1)
        self.assertEqual(result["senders"]["automated"]["messages"], 3)

    def test_group_chats_are_unaffected(self):
        members = (SHORT, "AB-SHOP", STRANGER)
        messages = [self.msg(group=1, handle=h, members=members)
                    for h in members]
        result = self.run_stats(messages)
        self.assertEqual(result["totals"]["total"], 3)
        self.assertEqual(result["top_groups"][0]["total"], 3)
        for kind in ("automated", "unsaved"):
            self.assertEqual(result["senders"][kind]["senders"], 0)

    def test_include_automated(self):
        contacts = named({SHORT: "Saved Bank", PAT: "Pat"})
        messages = (self.chat(SHORT, 5, me_every=0)
                    + self.chat(STRANGER, 3, me_every=0) + self.chat(PAT, 2))
        result = self.run_stats(messages, contacts, include_automated=True)
        self.assertEqual(result["totals"]["total"], 10)
        self.assertEqual(
            [(r["name"], r["kind"]) for r in result["top_contacts"]],
            [("Saved Bank", "automated"), (STRANGER, "automated"),
             ("Pat", "contact")])
        self.assertEqual(result["senders"]["automated"],
                         {"senders": 2, "messages": 8, "excluded": False})
        self.assertEqual(result["coverage"]["percent"], 20.0)
        self.assertEqual(result["coverage"]["top_contacts_resolved"], 1)

    def test_contact_with_an_extra_short_code(self):
        contacts = named({SHORT: "Pat", PAT: "Pat"})
        result = self.run_stats(
            self.chat(SHORT, 5) + self.chat(PAT, 2), contacts)
        self.assertEqual(result["top_contacts"][0]["total"], 2)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = temp.name
        self.path = os.path.join(self.temp, "synthetic.db")
        self.contacts = os.path.join(self.temp, "AddressBook")

    def load(self):
        with db.open_copy(self.path) as messages_db:
            return messages_db.load_messages(2025)

    def edit(self, script):
        with contextlib.closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(script)

    def test_loads_guids_and_participants(self):
        fixtures.build_db(self.path, [dict(
            date=apple_date(2025, 2, 2), chats=(2,), guid="ME",
            associated_message_guid="p:0/OTHER", associated_message_type=2000)])
        self.edit("INSERT INTO handle VALUES (2, 'b@example.com');"
                  "INSERT INTO chat_handle_join VALUES (2, 2);"
                  "INSERT INTO chat_handle_join VALUES (2, 2);")
        message, = self.load()
        self.assertEqual(message.guid, "ME")
        self.assertEqual(message.associated_message_guid, "p:0/OTHER")
        self.assertEqual(message.chat_participants,
                         ("+15555550100", "b@example.com"))
        self.assertNotIn("example.com", repr(message))

    def test_older_schema(self):
        fixtures.build_db(
            self.path, [dict(date=apple_date(2025, 2, 2))],
            omit=("guid", "associated_message_guid"))
        self.edit("DROP TABLE chat_handle_join;")
        message, = self.load()
        self.assertIsNone(message.guid)
        self.assertIsNone(message.associated_message_guid)
        self.assertEqual(message.chat_participants, ())
        self.assertEqual(classify.counterpart(message), "+15555550100")

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(ROOT, "wrapped.py"),
             "--year", "2025", "--db", self.path,
             "--contacts", self.contacts, "--no-open",
             "--out", os.path.join(self.temp, "story.html")] + list(args),
            capture_output=True, encoding="utf-8")

    def build_cli_data(self):
        when = apple_date(2025, 4, 4, 12)
        fixtures.build_db(self.path, [
            dict(date=when,
                 text="my private sentence about " + "walruses " * 5,
                 is_from_me=1, handle_id=0, guid="A"),
            dict(date=when, text="their confidential reply", guid="B"),
            dict(date=when, is_from_me=1, handle_id=0,
                 associated_message_type=2001, associated_message_guid="p:0/B"),
            dict(date=when, text="bank code message", handle_id=2,
                 chats=(3,)),
            dict(date=when, text="group words", chats=(2,)),
        ])
        self.edit("INSERT INTO handle VALUES (2, '555123');"
                  "INSERT INTO chat VALUES (3, '555123', '', 45);"
                  "INSERT INTO chat_handle_join VALUES (3, 2);")
        build_address_book(self.contacts, [
            dict(first="Zelda", phones=["+15555550100"])])

    def test_command_line_and_json(self):
        self.build_cli_data()
        output = os.path.join(self.temp, "stats.json")
        result = self.run_cli("--json", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("(all messages, before filtering)", result.stdout)
        self.assertIn("automated senders excluded", result.stdout)
        self.assertIn("1. Zelda: 2 (1 sent, 1 received)", result.stdout)
        self.assertIn("1. Synthetic Group: 1", result.stdout)
        self.assertIn("walruses", result.stdout)  # a signature word
        with open(output, encoding="utf-8") as handle:
            data = json.load(handle)
        self.assertEqual(data["totals"],
                         {"total": 3, "sent": 1, "received": 2})
        self.assertEqual(data["top_emojis"], [{"emoji": "👍", "count": 1}])
        self.assertEqual(data["senders"]["automated"]["messages"], 1)
        for body in ("my private sentence", "confidential reply",
                     "bank code message", "group words"):
            self.assertNotIn(body, result.stdout + json.dumps(data))

    def test_command_line_include_automated(self):
        self.build_cli_data()
        result = self.run_cli("--include-automated")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("automated senders included", result.stdout)
        self.assertIn("Total: 4 (1 sent, 3 received)", result.stdout)
        self.assertIn("555123", result.stdout)

    def test_command_line_empty_year_and_bad_json_path(self):
        fixtures.build_db(self.path)
        output = os.path.join(self.temp, "empty.json")
        result = self.run_cli("--json", output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(os.path.exists(output))
        result = self.run_cli("--json", os.path.join(self.temp, "no", "x.json"))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("Traceback", result.stderr)

    def test_control_characters_are_not_printed(self):
        fixtures.build_db(self.path, [
            dict(date=apple_date(2025, 4, 4), chats=(2,))])
        self.edit("UPDATE chat SET display_name = 'Evil\x1b[2J' WHERE ROWID=2")
        result = self.run_cli()
        self.assertNotIn("\x1b", result.stdout)


if __name__ == "__main__":
    unittest.main()
