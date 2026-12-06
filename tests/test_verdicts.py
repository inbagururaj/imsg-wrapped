import copy
import unittest

from imw import render, stats, verdicts
from tests.test_render import sample_result
from tests.test_stats import Maker


class VolumeTests(unittest.TestCase):
    def test_boundaries(self):
        headlines = {total: verdicts.volume_tier(total)[0] for total in (
            0, 1, 99, 100, 999, 1000, 4999, 5000, 19999, 20000, 49999, 50000,
            10 ** 7)}
        self.assertEqual(headlines, {
            0: "Short and sweet.", 1: "Short and sweet.",
            99: "Short and sweet.", 100: "Keeping it breezy.",
            999: "Keeping it breezy.", 1000: "Steady chatter.",
            4999: "Steady chatter.", 5000: "You were busy.",
            19999: "You were busy.", 20000: "Seriously chatty.",
            49999: "Seriously chatty.", 50000: "Legendary volume.",
            10 ** 7: "Legendary volume."})


class RatioTests(unittest.TestCase):
    def test_boundaries(self):
        for sent, received, expected in (
                (100, 0, "You sent more"), (55, 45, "You sent more"),
                (549, 451, "nearly even"), (50, 50, "nearly even"),
                (451, 549, "nearly even"), (45, 55, "More came in"),
                (0, 100, "More came in")):
            with self.subTest(sent=sent, received=received):
                self.assertIn(expected,
                              verdicts.ratio_verdict(sent, received))


class InitiatorTests(unittest.TestCase):
    def test_boundaries(self):
        for started, total, expected in (
                (1000, 1000, "You break the ice."),
                (650, 1000, "You break the ice."), (649, 1000, "Often first."),
                (550, 1000, "Often first."),
                (549, 1000, "Right down the middle."),
                (451, 1000, "Right down the middle."),
                (450, 1000, "Often second."), (351, 1000, "Often second."),
                (350, 1000, "Happy to reply."), (0, 1000, "Happy to reply."),
                (2, 3, "You break the ice."), (1, 3, "Happy to reply.")):
            with self.subTest(started=started, total=total):
                self.assertEqual(
                    verdicts.initiator_tier(started, total)[0], expected)


class WeekdayAndEmojiTests(unittest.TestCase):
    def test_every_weekday(self):
        # 1 December 2025 was a Monday.
        self.assertEqual(
            [verdicts.weekday_copy("2025-12-%02d" % d)[0]
             for d in range(1, 8)],
            "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split())
        self.assertEqual(verdicts.weekday_copy("2025-11-29")[:2],
                         ("Saturday", "Saturday spree."))
        for day, headline, _ in verdicts.WEEKDAYS:
            self.assertTrue(headline)

    def test_emoji(self):
        self.assertIn("laugh", verdicts.emoji_verdict("😂"))
        self.assertEqual(verdicts.emoji_verdict("🥝"), "🥝 was your go-to.")

    def test_clear_favorite_boundary(self):
        result = sample_result()
        for counts, expected in (
                ((5, 3, 2), "One clear favorite."),
                ((5, 3, 3), "Your emoji lineup."),
                ((1,), "One clear favorite.")):
            result["top_emojis"] = [
                {"emoji": "🥝", "count": count} for count in counts]
            self.assertEqual(
                verdicts.story_copy(2025, result)["emojis"]["headline"],
                expected)


class ShortNameTests(unittest.TestCase):
    def test_names(self):
        for name, expected in (
                ("Pat", "Pat"), ("Sam Okafor", "Sam Okafor"),
                ("Abcdefg Hijklm", "Abcdefg Hijklm"),
                ("Abcdefg Hijklmn", "Abcdefg"),
                ("Zibbonet Quillfeatherby", "Zibbonet"),
                ("  Pat \n Lee ", "Pat Lee"), ("‮Pat", "Pat"),
                ("Imaginary Llama Orchestra", None),
                ("Dr. Featherstonehaugh", None),
                ("The Featherstonehaughs", None),
                ("Wolfeschlegelsteinhausen", None),
                ("+15555550100", None), ("someone@example.com", None),
                ("🔥🔥", None), ("", None)):
            self.assertEqual(verdicts.short_name(name), expected, repr(name))


FANNING = {"kind": "fanning", "name": "Sam", "unanswered": 18, "turns": 60,
           "percent": 30.0, "average": 12.0, "z": 4.29}


class ReplyCopyTests(unittest.TestCase):
    def line(self, **changes):
        result = sample_result()
        result["reply"] = dict(FANNING, **changes)
        return verdicts.story_copy(2025, result)["reply"]

    def test_both_directions(self):
        numbers = "18 of 60 times, no reply within 12 hours. Your average is 12%."
        for kind, headline in (("fanning", "Stop fanning Sam."),
                               ("fanned", "Stop getting fanned by Sam.")):
            line = self.line(kind=kind)
            self.assertEqual((line["headline"], line["verdict"]),
                             (headline, numbers))
            self.assertNotIn("Sam", line["teaser"])

    def test_reach_out(self):
        result = sample_result()
        result["reply"] = {"kind": "reach_out", "name": "Sam",
                           "earlier": 1200, "later": 30}
        line = verdicts.story_copy(2025, result)["reply"]
        self.assertEqual(line["headline"], "Text Sam more.")
        self.assertEqual(
            line["verdict"],
            "1,200 messages in the first half of the year, 30 in the second.")
        self.assertNotIn("Sam", line["teaser"])

    def test_without_a_usable_name(self):
        for kind, headline in (
                ("fanning", "Stop fanning this one."),
                ("fanned", "Stop getting fanned by this one.")):
            self.assertEqual(
                self.line(kind=kind, name="+15555550100")["headline"], headline)

    def test_a_tiny_average_is_not_none(self):
        self.assertIn("Your average is under 1%.",
                      self.line(average=0.4)["verdict"])

    def test_no_reply_card(self):
        self.assertNotIn("reply", verdicts.story_copy(2025, sample_result()))


class TeaserTests(unittest.TestCase):
    def test_ranked_cards_and_hidden_winners_have_one(self):
        result = StoryCopyTests().full()
        made = verdicts.story_copy(2025, result)
        self.assertEqual(
            {card for card, line in made.items() if "teaser" in line},
            {"contacts", "groups", "emojis", "words", "style", "reply",
             "initiator", "busiest_day"})
        winners = ["Pat", "Trip", "🍍", "volcano", "Sam", "Zibbonet"]
        winners += [day for day, _, _ in verdicts.WEEKDAYS]
        for line in made.values():
            for winner in winners:
                self.assertNotIn(winner, line.get("teaser", ""))

    def test_one_timing_card(self):
        result = StoryCopyTests().full()
        for timing, shown, other in (
                ("early_bird_duo", "early_bird", "three_am"),
                ("three_am_bestie", "three_am", "early_bird")):
            result["timing_award"] = timing
            made = verdicts.story_copy(2025, result)
            self.assertIn(shown, made)
            self.assertNotIn(other, made)


class StoryCopyTests(unittest.TestCase):
    def full(self):
        result = sample_result()
        winner = {"name": "Zibbonet Quillfeatherby", "percent": 50.0,
                  "score": 2.0, "z": 3.0}
        result["awards"] = {"early_bird_duo": winner,
                            "three_am_bestie": winner}
        result["timing_award"] = "early_bird_duo"
        result["reply"] = dict(FANNING)
        result["top_words"] = [{"word": "volcano", "count": 6}]
        return result

    def test_every_shown_card_has_copy(self):
        msg = Maker()
        for result in (self.full(), sample_result(), stats.compute_stats([]),
                       stats.compute_stats([msg(group=1)])):
            made = verdicts.story_copy(2025, result)
            self.assertEqual(set(made), set(render.card_ids(result)))
            for line in made.values():
                self.assertTrue(line["headline"] and line["verdict"])

    def test_deterministic_and_leaves_names_alone(self):
        result = self.full()
        before = copy.deepcopy(result)
        made = verdicts.story_copy(2025, result)
        self.assertEqual(made, verdicts.story_copy(2025, result))
        self.assertEqual(result, before)
        self.assertEqual(made["early_bird"]["verdict"],
                         "You and Zibbonet: the early shift.")

    def test_headline_without_a_usable_name(self):
        result = self.full()
        result["top_contacts"][0]["name"] = "Imaginary Llama Orchestra"
        result["awards"]["three_am_bestie"]["name"] = "+15555550100"
        result["timing_award"] = "three_am_bestie"
        made = verdicts.story_copy(2025, result)
        self.assertEqual(made["contacts"]["headline"], "Your top chats.")
        self.assertEqual(made["three_am"]["verdict"],
                         "This chat keeps late hours.")

    def test_tie_and_leader(self):
        result = self.full()
        self.assertEqual(
            verdicts.story_copy(2025, result)["contacts"]["headline"],
            "Pat tops the list.")
        result["top_contacts"][1]["total"] = result["top_contacts"][0]["total"]
        self.assertEqual(
            verdicts.story_copy(2025, result)["contacts"]["headline"],
            "Neck and neck at the top.")


class NamelessTests(unittest.TestCase):
    def test_tiers(self):
        for card, key, value, expected in (
                ("contacts", "concentration", {"top1_percent": 50.0},
                 "Half or more, one chat."),
                ("contacts", "concentration", {"top1_percent": 49.9},
                 "One chat takes a big slice."),
                ("contacts", "concentration", {"top1_percent": 24.9},
                 "You spread it around."),
                ("groups", "group_overview", {"percent": 50.0},
                 "Group chat takes the stage."),
                ("groups", "group_overview", {"percent": 20.0},
                 "A solid slice of group chat."),
                ("groups", "group_overview", {"percent": 0.1},
                 "Mostly one-on-one.")):
            line = verdicts._nameless_card(card, {key: value})
            self.assertEqual(line["headline"], expected, value)
            self.assertTrue(line["teaser"])

    def test_the_texting_style_card(self):
        result = sample_result()
        for length, headline in ((12.0, "You write it all out."),
                                 (5.0, "A sentence at a time."),
                                 (0.0, "Short and snappy.")):
            result["writing"]["words_per_message"] = length
            line = verdicts.story_copy(2025, result)["style"]
            self.assertEqual(
                (line["headline"], line["teaser"]),
                (headline, "How do you text?"))
        result["writing"]["words_per_message"] = None
        self.assertNotIn("style", verdicts.story_copy(2025, result))

    def test_the_reply_card(self):
        for kind, headline in (("fanning", "Stop fanning this one."),
                               ("fanned", "Stop getting fanned by this one.")):
            line = verdicts._nameless_card("reply", {"reply": {
                "kind": kind, "unanswered": 1800, "turns": 6000}})
            self.assertEqual(
                (line["headline"], line["verdict"]),
                (headline, "That is 1,800 of 6,000 times."))


if __name__ == "__main__":
    unittest.main()
