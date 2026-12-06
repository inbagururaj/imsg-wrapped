"""The reply card's rules, on synthetic messages."""
import random
import unittest
from datetime import datetime, timedelta, timezone

import wrapped
from tests.test_stats import PAT, PAT_EMAIL, SAM, SHORT, STRANGER, StatsCase

YEAR = datetime(2025, 1, 1, 12, tzinfo=timezone.utc)
QUICK = timedelta(hours=1)
SLOW = timedelta(hours=13)
LIMIT = timedelta(hours=12)
SECOND = timedelta(seconds=1)


class ReplyCase(StatsCase):
    def talk(self, handle, rounds, ignored=0, snubbed=0, start=YEAR,
             slow=SLOW, quick=QUICK, extra=0):
        """rounds of one message of theirs and then one of mine.

        I leave the first `ignored` of theirs unanswered (my reply comes after
        `slow`), and they the first `snubbed` of mine. My very last message gets
        nothing at all, so with snubbed below rounds, `snubbed` + 1 of mine go
        unanswered. extra adds messages to their first turn.
        """
        messages = [self.msg(start, handle=handle) for _ in range(extra)]
        when = start
        for i in range(rounds):
            messages.append(self.msg(when, handle=handle))
            when += slow if i < ignored else quick
            messages.append(self.msg(when, handle=handle, me=True))
            when += slow if i < snubbed else quick
        return messages

    def later(self, when=YEAR + timedelta(days=360)):
        """A group message, which only says how far the data reaches."""
        return [self.msg(when, group=9)]

    def reply(self, messages, **options):
        return self.run_stats(messages, **options)["reply"]

    def fan(self, messages, **options):
        """The reply card unless it is the fallback, which has its own tests."""
        found = self.reply(messages, **options)
        return found if found and found["kind"] != "reach_out" else None


def z(count, turns, share):
    return round((count - turns * share)
                 / (turns * share * (1 - share)) ** .5, 2)


class DirectionTests(ReplyCase):
    def test_fanning(self):
        result = self.reply(self.talk(PAT, 60, ignored=18)
                            + self.talk(SAM, 100) + self.later())
        self.assertEqual(result, {
            "kind": "fanning", "name": "Pat", "unanswered": 18, "turns": 60,
            "percent": 30.0, "average": 11.2, "z": z(18, 60, 18 / 160)})

    def test_fanned(self):
        result = self.reply(self.talk(PAT, 60, snubbed=17)
                            + self.talk(SAM, 100) + self.later())
        self.assertEqual(result, {
            "kind": "fanned", "name": "Pat", "unanswered": 18, "turns": 60,
            "percent": 30.0, "average": 11.9, "z": z(18, 60, 19 / 160)})

    def test_the_highest_z_of_either_direction(self):
        base = self.talk(STRANGER, 200) + self.later()
        for ignored, snubbed, kind, name in (
                (30, 19, "fanning", "Pat"), (15, 34, "fanned", "Sam")):
            result = self.reply(self.talk(PAT, 60, ignored=ignored)
                                + self.talk(SAM, 60, snubbed=snubbed) + base)
            self.assertEqual((result["kind"], result["name"]), (kind, name))

    def test_ties_are_deterministic(self):
        messages = (self.talk(SAM, 60, ignored=18)
                    + self.talk(PAT, 60, ignored=18)
                    + self.talk(STRANGER, 200) + self.later())
        for seed in range(4):
            random.Random(seed).shuffle(messages)
            self.assertEqual(self.reply(messages)["name"], "Pat")


class BoundaryTests(ReplyCase):
    def fanning(self, **options):
        return self.fan(self.talk(PAT, 60, ignored=18, **options)
                          + self.talk(SAM, 100) + self.later())

    def test_twelve_hours_exactly_is_answered(self):
        self.assertIsNone(self.fanning(slow=LIMIT))
        result = self.fanning(slow=LIMIT + SECOND)
        self.assertEqual((result["unanswered"], result["turns"]), (18, 60))

    def test_the_time_runs_from_the_last_message_of_a_turn(self):
        # A turn begun 20 hours before the answer, whose last message was 1 hour
        # before it, is answered.
        messages = self.talk(PAT, 60, ignored=18) + self.talk(SAM, 100)
        theirs = [m for m in messages
                  if m.handle_id == PAT and not m.is_from_me]
        for message in theirs[:18]:
            messages.append(self.msg(message.date + SLOW - QUICK, handle=PAT))
        self.assertIsNone(self.fan(messages + self.later()))

    def test_recent_turns_are_left_out(self):
        messages = self.talk(PAT, 60, ignored=18) + self.talk(SAM, 100)
        asked = YEAR + timedelta(days=300)
        messages.append(self.msg(asked, handle=PAT))
        for age, turns, unanswered in (
                (LIMIT - SECOND, 60, 18), (LIMIT, 61, 19),
                (timedelta(0), 60, 18)):
            with self.subTest(age=age):
                result = self.reply(messages + self.later(asked + age))
                self.assertEqual((result["turns"], result["unanswered"]),
                                 (turns, unanswered))

    def test_even_an_answered_recent_turn_is_left_out(self):
        messages = self.talk(PAT, 60, ignored=18) + self.talk(SAM, 100)
        asked = YEAR + timedelta(days=300)
        messages += [self.msg(asked, handle=PAT),
                     self.msg(asked + QUICK, handle=PAT, me=True)]
        self.assertEqual(self.reply(messages)["turns"], 60)


class TapbackTests(ReplyCase):
    def after(self, delay, tapback=2001, me=True):
        """60 rounds with 18 of theirs ignored, each then given a Tapback."""
        messages = self.talk(PAT, 60, ignored=18)
        theirs = [m for m in messages if not m.is_from_me][:18]
        messages += [
            self.msg(m.date + delay, handle=PAT, me=me, tapback=tapback,
                     target=m.guid) for m in theirs]
        return self.fan(messages + self.talk(SAM, 100) + self.later())

    def test_a_tapback_in_time_is_a_reply(self):
        for tapback in (2000, 2005, 2006, 2007):
            self.assertIsNone(self.after(QUICK, tapback), tapback)
        self.assertIsNone(self.after(LIMIT))

    def test_too_late_removed_or_my_own_side_is_not(self):
        for result in (self.after(LIMIT + SECOND), self.after(QUICK, 3001),
                       self.after(QUICK, me=False)):
            self.assertEqual(result["unanswered"], 18)

    def test_their_tapback_answers_me(self):
        messages = self.talk(PAT, 60, snubbed=17)
        mine = [m for m in messages if m.is_from_me][:17]
        messages += [self.msg(m.date + QUICK, handle=PAT, tapback=2000)
                     for m in mine]
        self.assertIsNone(
            self.fan(messages + self.talk(SAM, 100) + self.later()))


class ThresholdTests(ReplyCase):
    def result(self, rounds, ignored, extra=0, others=200):
        return self.fan(self.talk(PAT, rounds, ignored=ignored, extra=extra)
                          + self.talk(SAM, others) + self.later())

    def test_a_hundred_messages(self):
        self.assertIsNone(self.result(45, 20, extra=9))
        self.assertEqual(self.result(45, 20, extra=10)["kind"], "fanning")

    def test_twenty_turns(self):
        self.assertIsNone(self.result(19, 10, extra=70))
        self.assertEqual(self.result(20, 10, extra=70)["turns"], 20)

    def test_five_unanswered(self):
        self.assertIsNone(self.result(60, 4))
        self.assertEqual(self.result(60, 5)["unanswered"], 5)

    def test_z_of_two_is_enough(self):
        # p = 40 / 200 = 0.2, so for 28 of 100 turns z = 8 / 4 exactly.
        for count, found in ((27, False), (28, True)):
            result = self.fan(
                self.talk(PAT, 100, ignored=count)
                + self.talk(SAM, 100, ignored=40 - count) + self.later())
            self.assertEqual(result is not None, found, count)
        self.assertEqual(result["z"], 2.0)

    def test_nobody_answers_anybody(self):
        self.assertIsNone(
            self.fan(self.talk(PAT, 60, ignored=60) + self.later()))


class WhoTakesPartTests(ReplyCase):
    def test_merged_handles(self):
        messages = (self.talk(PAT, 30, ignored=9)
                    + self.talk(PAT_EMAIL, 30, ignored=9,
                                start=YEAR + timedelta(days=100))
                    + self.talk(SAM, 100) + self.later())
        result = self.reply(messages)
        self.assertEqual((result["name"], result["turns"]), ("Pat", 60))

    def test_groups_take_no_part(self):
        messages = [self.msg(YEAR + timedelta(days=i), group=2)
                    for i in range(200)]
        self.assertIsNone(self.fan(messages + self.later()))

    def test_excluded_contacts_are_gone(self):
        messages = (self.talk(PAT, 60, ignored=30)
                    + self.talk(STRANGER, 60, ignored=15)
                    + self.talk(SAM, 200) + self.later())
        self.assertEqual(self.reply(messages)["name"], "Pat")
        result = self.run_stats(messages, exclude=["pat"])
        self.assertEqual(result["reply"]["name"], STRANGER)
        self.assertEqual(result["reply"]["average"], round(1500 / 260, 1))
        self.assertNotIn("Pat", str(result["reply"]))

    def test_automated_senders_never_even_when_included(self):
        messages = [self.msg(YEAR + timedelta(days=i), handle=SHORT)
                    for i in range(150)]
        messages += self.talk(SAM, 100) + self.later()
        self.assertIsNone(self.fan(messages, include_automated=True))


class PrintedTests(ReplyCase):
    def printed(self, messages):
        return wrapped.format_stats(2025, self.run_stats(messages))

    def test_what_the_terminal_says(self):
        text = self.printed(self.talk(PAT, 60, ignored=18)
                            + self.talk(SAM, 100) + self.later())
        self.assertIn("Reply card: you are fanning Pat (18 of 60 unanswered, "
                      "average 11.2%", text)
        text = self.printed(
            self.chat(PAT, 80, start=YEAR)
            + self.later(YEAR + timedelta(days=300)))
        self.assertIn("Reply card: text Pat more (80 messages, then 0)", text)
        self.assertIn("Timing award in the story: neither", text)
        self.assertIn("Reply card: nothing to show", self.printed([]))


class FallbackTests(ReplyCase):
    def halves(self, handle, earlier, later):
        """Quick back and forth, so that no one is left waiting."""
        return (self.chat(handle, earlier, start=YEAR + timedelta(days=40))
                + self.chat(handle, later, start=YEAR + timedelta(days=280)))

    def test_a_drop_of_half(self):
        end = self.later(datetime(2025, 12, 31, 12, tzinfo=timezone.utc))
        self.assertEqual(
            self.reply(self.halves(PAT, 100, 50) + end),
            {"kind": "reach_out", "name": "Pat", "earlier": 100, "later": 50})
        self.assertIsNone(self.reply(self.halves(PAT, 100, 51) + end))
        self.assertIsNone(self.reply(self.halves(PAT, 49, 0) + end))
        self.assertEqual(
            self.reply(self.halves(PAT, 50, 0) + end)["earlier"], 50)
        self.assertIsNone(self.reply(self.halves(PAT, 50, 90) + end))

    def test_the_biggest_drop(self):
        end = self.later(datetime(2025, 12, 31, 12, tzinfo=timezone.utc))
        messages = self.halves(PAT, 60, 0) + self.halves(SAM, 200, 90) + end
        self.assertEqual(self.reply(messages)["name"], "Sam")

    def test_halves_of_the_elapsed_year(self):
        # With data up to early April, the middle is in mid February.
        messages = (self.chat(PAT, 60, start=YEAR + timedelta(days=10))
                    + self.later(YEAR + timedelta(days=90)))
        self.assertEqual(self.reply(messages)["later"], 0)
        messages = (self.chat(PAT, 60, start=YEAR + timedelta(days=60))
                    + self.later(YEAR + timedelta(days=90)))
        self.assertIsNone(self.reply(messages))

    def test_only_the_top_twenty(self):
        end = self.later(datetime(2025, 12, 31, 12, tzinfo=timezone.utc))
        busy = []
        for n in range(20):
            busy += self.halves("+155555501%02d" % n, 0, 80)
        faded = self.halves(PAT, 60, 0)
        self.assertEqual(self.reply(busy[80:] + faded + end)["name"], "Pat")
        self.assertIsNone(self.reply(busy + faded + end))

    def test_a_reply_award_comes_first(self):
        messages = (self.talk(PAT, 60, ignored=18) + self.talk(SAM, 100)
                    + self.later(datetime(2025, 12, 31, tzinfo=timezone.utc)))
        self.assertEqual(self.reply(messages)["kind"], "fanning")

    def test_nothing_to_say(self):
        self.assertIsNone(self.reply([]))
        self.assertIsNone(self.reply(self.chat(PAT, 6)))
        self.assertIsNone(self.reply(self.later()))


if __name__ == "__main__":
    unittest.main()
