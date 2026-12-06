"""Headlines and one-line verdicts for the story, chosen from the stats.

Everything here is deterministic. The lines describe counts and nothing else:
they never judge anyone or guess what a number says about a relationship.
"""
import unicodedata
from datetime import date

SHORT_NAME_LIMIT = 14
_NOT_FIRST_NAMES = frozenset(
    "a an the my our dr mr mrs ms mx miss prof sir coach new old".split())

# (smallest total of the tier, headline, verdict)
VOLUME_TIERS = (
    (50000, "Legendary volume.", "Your keyboard deserves a vacation."),
    (20000, "Seriously chatty.", "That is a lot of buzzing pockets."),
    (5000, "You were busy.", "Your thumbs put in real work."),
    (1000, "Steady chatter.", "A solid year of back-and-forth."),
    (100, "Keeping it breezy.", "An easygoing year for your thumbs."),
    (0, "Short and sweet.", "Small number, still a whole year."),
)

# Percentages of all messages that you sent.
SENT_HEAVY = 55
SENT_LIGHT = 45

# For the share of conversations you started: 65% or more, 55% or more, between
# 45% and 55%, above 35%, and the rest.
INITIATOR_TIERS = (
    ("You break the ice.", "Most of the time, the first message was yours."),
    ("Often first.", "You opened more than half of them."),
    ("Right down the middle.", "Openers were split almost evenly."),
    ("Often second.", "More than half began with an incoming message."),
    ("Happy to reply.", "Most of them began with an incoming message."),
)

# Monday first, as date.weekday() counts.
WEEKDAYS = (
    ("Monday", "Monday came in loud.", "Not a sleepy start to the week."),
    ("Tuesday", "A Tuesday to remember.", "Who says Tuesdays are quiet?"),
    ("Wednesday", "Midweek mayhem.", "The middle of the week hit its peak."),
    ("Thursday", "Thursday went off.", "The weekend could not wait."),
    ("Friday", "Friday did Friday things.", "A big finish to the week."),
    ("Saturday", "Saturday spree.", "Weekend thumbs, fully charged."),
    ("Sunday", "Sunday surge.", "So much for a day of rest."),
)

EMOJI_VERDICTS = {
    "😂": "The official laugh track of your year.",
    "🤣": "Rolling on the floor, repeatedly.",
    "💀": "Apparently a lot of things were that funny.",
    "😭": "Feelings, delivered at full volume.",
    "❤️": "A classic red heart, on repeat.",
    "👍": "Efficient. Clear. Approved.",
    "👎": "A critic with a clear signal.",
    "🔥": "Things were heating up all year.",
    "✨": "Sparkle, added to taste.",
    "🙏": "Please, thank you, or high five. It does it all.",
    "🥹": "A soft-focus kind of year.",
    "😊": "Warm and sunny, as emojis go.",
    "🎉": "Any excuse for confetti.",
    "👀": "Always watching this space.",
    "‼️": "Emphasis!! Delivered!!",
    "❓": "A year of excellent questions.",
}


def volume_tier(total):
    """(headline, verdict) for a number of messages."""
    for smallest, headline, verdict in VOLUME_TIERS:
        if total >= smallest:
            return headline, verdict


def ratio_verdict(sent, received):
    total = sent + received
    # Whole numbers, so that the boundaries are exact.
    if sent * 100 >= SENT_HEAVY * total:
        return "You sent more than you got. Chief of dispatch."
    if sent * 100 <= SENT_LIGHT * total:
        return "More came in than went out. Busy inbox."
    return "Sent and received came out nearly even."


def initiator_tier(started, conversations):
    """(headline, verdict) for the share of conversations you started."""
    mine = started * 100
    if mine >= 65 * conversations:
        tier = 0
    elif mine >= 55 * conversations:
        tier = 1
    elif mine > 45 * conversations:
        tier = 2
    elif mine > 35 * conversations:
        tier = 3
    else:
        tier = 4
    return INITIATOR_TIERS[tier]


def weekday_copy(iso_day):
    """(weekday, headline, verdict) for a "YYYY-MM-DD" date."""
    year, month, day = map(int, iso_day.split("-"))
    return WEEKDAYS[date(year, month, day).weekday()]


def emoji_verdict(emoji):
    return EMOJI_VERDICTS.get(emoji, "%s was your go-to." % emoji)


def short_name(name):
    """A name short enough for a headline, or None. Used for headlines only.

    The whole name if it fits, else the first of two words. Numbers, emails and
    longer names (often not a person's) get no headline of their own.
    """
    if "@" in name or any(c.isdigit() for c in name):
        return None
    # Drop control and direction characters, which could garble the sentence.
    words = "".join(
        c for c in name
        if unicodedata.category(c)[0] != "C" or c == "‍").split()
    if not words or not any(c.isalpha() for c in "".join(words)):
        return None
    whole = " ".join(words)
    if len(whole) <= SHORT_NAME_LIMIT:
        return whole
    first = words[0]
    if (len(words) == 2 and 2 <= len(first) <= SHORT_NAME_LIMIT
            and first.rstrip(".,").lower() not in _NOT_FIRST_NAMES
            and first[-1].isalpha()):
        return first
    return None


# Shown before the winner of a card is: none may hint at who or what won.
TEASERS = {
    "contacts": "Who tops your chats?",
    "groups": "Which group was loudest?",
    "emojis": "Which emoji won?",
    "words": "Your number one word is…",
    "style": "How do you text?",
    "initiator": "Who texts first?",
    "busiest_day": "One day beat them all.",
}

# The same teaser for both directions, so that it gives neither away.
_HANGING = "One chat leaves a lot hanging."
# kind: (teaser, headline with a name, headline without a usable one)
REPLY_HEADLINES = {
    "fanning": (_HANGING, "Stop fanning %s.", "Stop fanning this one."),
    "fanned": (_HANGING, "Stop getting fanned by %s.",
               "Stop getting fanned by this one."),
    "reach_out": ("One chat has slowed down.",
                  "Text %s more.", "Text this one more."),
}


def _line(headline, verdict):
    return {"headline": headline, "verdict": verdict}


def _contacts(rows):
    top = rows[0]
    verdict = "%s messages in your busiest 1-on-1 chat." % format(
        top["total"], ",")
    if top["total"] == 1:
        verdict = "1 message in your busiest 1-on-1 chat."
    if len(rows) > 1 and rows[1]["total"] == top["total"]:
        return _line("Neck and neck at the top.", verdict)
    name = short_name(top["name"])
    if name is None:
        return _line("Your top chats.", verdict)
    return _line("%s tops the list." % name, verdict)


def _groups(rows):
    total = rows[0]["total"]
    verdict = ("The top one alone logged %s messages." % format(total, ",")
               if total != 1 else "The top one logged 1 message.")
    return _line("The group chat leaderboard.", verdict)


def _emojis(rows):
    leader = rows[0]["count"]
    clear = leader * 2 >= sum(row["count"] for row in rows)
    return _line("One clear favorite." if clear else "Your emoji lineup.",
                 emoji_verdict(rows[0]["emoji"]))


def _words(rows):
    count = rows[0]["count"]
    return _line("Words you reach for.",
                 "Your number one showed up %s times." % format(count, ","))


def _award(headline, plain, personal, winner):
    name = short_name(winner["name"])
    return _line(headline, plain if name is None else personal % name)


def _share(value):
    """A percentage in whole numbers, never rounding something down to none."""
    return "under 1%" if 0 < value < .5 else "%.0f%%" % value


def _reply(reply):
    teaser, personal, plain = REPLY_HEADLINES[reply["kind"]]
    name = short_name(reply["name"])
    if reply["kind"] == "reach_out":
        verdict = (
            "%s messages in the first half of the year, %s in the second."
            % (format(reply["earlier"], ","), format(reply["later"], ",")))
    else:
        verdict = (
            "%s of %s times, no reply within 12 hours. Your average is %s."
            % (format(reply["unanswered"], ","), format(reply["turns"], ","),
               _share(reply["average"])))
    line = _line(plain if name is None else personal % name, verdict)
    line["teaser"] = teaser
    return line


def story_copy(year, result):
    """{card id: {"headline", "verdict"}} for every card that has data.

    A card that builds up to its winner also has a "teaser", the headline shown
    until then.
    """
    totals = result["totals"]
    awards = result["awards"]
    timing = result["timing_award"]
    start = result["initiator"]
    day = result["busiest_day"]
    copy = {}
    if totals["total"]:
        headline, verdict = volume_tier(totals["total"])
        copy["intro"] = _line("Your year in messages.",
                              "Let's see what %d added up to." % year)
        copy["total"] = _line(headline, ratio_verdict(
            totals["sent"], totals["received"]))
        copy["summary"] = _line("That's a wrap.", verdict)
    else:
        copy["intro"] = _line("A quiet year.",
                              "No messages were found for %d." % year)
    if result["top_contacts"]:
        copy["contacts"] = _contacts(result["top_contacts"])
    if result["top_groups"]:
        copy["groups"] = _groups(result["top_groups"])
    if result["top_emojis"]:
        copy["emojis"] = _emojis(result["top_emojis"])
    if result["top_words"]:
        copy["words"] = _words(result["top_words"])
    length = result["writing"]["words_per_message"]
    if length is not None:
        copy["style"] = _line(_tier(WRITING_TIERS, length),
                              "Counted from the messages you sent.")
    if timing == "early_bird_duo":
        copy["early_bird"] = _award(
            "Early Bird Duo", "This chat clocks in early.",
            "You and %s: the early shift.", awards["early_bird_duo"])
    if timing == "three_am_bestie":
        copy["three_am"] = _award(
            "3 AM Bestie", "This chat keeps late hours.",
            "You and %s: the night shift.", awards["three_am_bestie"])
    if result["reply"]:
        copy["reply"] = _reply(result["reply"])
    if start["conversations"]:
        copy["initiator"] = _line(*initiator_tier(
            start["started_by_me"], start["conversations"]))
    if day:
        weekday, headline, verdict = weekday_copy(day["date"])
        copy["busiest_day"] = _line(headline, verdict)
    for card, teaser in TEASERS.items():
        if card in copy:
            copy[card]["teaser"] = teaser
    return copy


# While names are hidden. These cards never mention anyone, so keep their lines.
_SAME_WITHOUT_NAMES = (
    "intro", "total", "emojis", "style", "initiator", "busiest_day", "summary")

# (smallest share of the tier, headline)
CONCENTRATION_TIERS = (
    (50, "Half or more, one chat."),
    (25, "One chat takes a big slice."),
    (0, "You spread it around."),
)
GROUP_SHARE_TIERS = (
    (50, "Group chat takes the stage."),
    (20, "A solid slice of group chat."),
    (0, "Mostly one-on-one."),
)
# (fewest words a message of the tier, headline)
WRITING_TIERS = (
    (12, "You write it all out."),
    (5, "A sentence at a time."),
    (0, "Short and snappy."),
)


def _tier(tiers, value):
    for smallest, headline in tiers:
        if value >= smallest:
            return headline


def _teased(teaser, headline, verdict):
    line = _line(headline, verdict)
    line["teaser"] = teaser
    return line


def _nameless_card(card, stats):
    """The line for a card that would otherwise name someone."""
    if card == "contacts":
        return _teased(
            "How much goes to one chat?",
            _tier(CONCENTRATION_TIERS, stats["concentration"]["top1_percent"]),
            "Measured across all your 1-on-1 messages.")
    if card == "groups":
        return _teased(
            "How much was group chat?",
            _tier(GROUP_SHARE_TIERS, stats["group_overview"]["percent"]),
            "Counting every message, sent and received.")
    if card == "reply":
        teaser, _, headline = REPLY_HEADLINES[stats["reply"]["kind"]]
        if stats["reply"]["kind"] == "reach_out":
            verdict = "From 1 January to your newest message."
        else:
            verdict = "That is %s of %s times." % (
                format(stats["reply"]["unanswered"], ","),
                format(stats["reply"]["turns"], ","))
        return _teased(teaser, headline, verdict)
    if card == "early_bird":
        return _line("Early Bird Duo", "This chat clocks in early.")
    if card == "three_am":
        return _line("3 AM Bestie", "This chat keeps late hours.")


def nameless_copy(year, result, stats):
    """story_copy for when names are hidden: the same cards, saying nothing of
    anyone, except that signature words are left out. Whatever replaces a line that could name someone is made from stats,
    which is render.without_names(result)."""
    full = story_copy(year, result)
    return {card: line if card in _SAME_WITHOUT_NAMES
            else _nameless_card(card, stats)
            for card, line in full.items() if card != "words"}
