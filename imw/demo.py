"""Invented messages for --demo.

Everything here is made up, from a random seed that depends only on the year, so
a year always tells the same story. Phone numbers are from the 555-01xx range
kept for fiction. Nothing on this Mac is read.
"""
import random
from datetime import date, datetime, timedelta

from .contacts import Contacts, handle_key
from .db import Message

# name: (handle, conversations, hours they tend to start in,
#        chance that I start one, chance that the last turn gets a Tapback,
#        whether they always get the last word)
_DAYTIME = (10, 11, 12, 13, 15, 16, 17, 18, 19, 20, 21)
PEOPLE = (
    ("Juniper Quill", "+15555550111", 330, _DAYTIME, .55, .92, False),
    ("Otto Fizzwick", "+15555550122", 240, _DAYTIME, .50, .20, True),
    ("Marlow Bumblesby", "+15555550133", 190, (1, 2, 21, 22, 23), .60, .90,
     False),
    ("Tansy Noodleman", "+15555550144", 150, (6, 7, 8, 17, 18), .70, .92,
     False),
    ("Pip Marmalade", "+15555550155", 110, _DAYTIME, .45, .90, False),
    ("Bex Thistledown", "+15555550166", 70, _DAYTIME, .50, .90, False),
    ("Cosmo Puddle", "+15555550177", 45, _DAYTIME, .40, .90, False),
)
# name: (members, bursts of messages)
GROUPS = (
    ("Waffle Council", (0, 1, 3), 130),
    ("Moon Gardeners", (2, 4), 90),
    ("The Sock Drawer", (0, 5, 6), 60),
    ("Pickle Parade", (1, 3, 4), 40),
    ("Tuesday Kazoo Club", (2, 6), 25),
)

# Favourites first: earlier words and emojis are picked more often.
_WORDS = ("waffles", "goblin", "pancake", "chaotic", "snacks", "wizard",
          "noodles", "legendary", "penguin", "trampoline", "biscuit", "volcano")
_EMOJIS = ("😂", "💀", "✨", "🔥", "😭", "🥹", "👀", "🎉")
# Made of words too common to count, so that the favourites stand out.
_LINES = (
    "the {} again", "so much {}", "omg {}", "we need {} now", "ok but {}",
    "not the {}", "who has the {}", "that was some {}", "{}",
)
# Tapback types: heart, thumbs up, laugh.
_TAPBACKS = (2000, 2001, 2003)


def _favourite(rng, items):
    return rng.choices(items, [1.0 / (i + 1) for i in range(len(items))])[0]


def _text(rng):
    text = rng.choice(_LINES).format(_favourite(rng, _WORDS))
    if rng.random() < .3:
        text += " " + _favourite(rng, _EMOJIS)
    return text


class _Writer:
    def __init__(self, rng):
        self.rng = rng
        self.rows = []  # (time, fields), in no particular order

    def add(self, when, **fields):
        guid = "demo-%d" % len(self.rows)
        self.rows.append((when, dict(fields, guid=guid)))
        return guid

    def messages(self):
        found = []
        ordered = sorted(self.rows, key=lambda row: row[0])
        for rowid, (when, fields) in enumerate(ordered, 1):
            found.append(Message(
                rowid=rowid, date=when.astimezone(), **fields))
        return found


def _moment(rng, year, hours, first_day=0, last_day=None):
    """A random time in one of hours, on a day of the year."""
    start = date(year, 1, 1)
    if last_day is None:
        last_day = (date(year, 12, 31) - start).days - 1
    day = start + timedelta(days=rng.randint(first_day, last_day))
    return datetime(day.year, day.month, day.day, rng.choice(hours),
                    rng.randrange(60), rng.randrange(60))


def _one_on_one(writer, year, chat_id, handle, conversations, hours, starts,
                reacts, last_word):
    rng = writer.rng
    chat = dict(chat_id=chat_id, chat_identifier=handle,
                chat_display_name=None, is_group=False,
                chat_participants=(handle,))

    def send(when, mine, **fields):
        values = dict(chat, is_from_me=mine, text=None,
                      handle_id=None if mine else handle,
                      associated_message_type=0,
                      associated_message_emoji=None)
        values.update(fields)
        return writer.add(when, **values)

    for _ in range(conversations):
        when = _moment(rng, year, hours)
        mine = rng.random() < starts
        turns = rng.randint(2, 6)
        if last_word and mine == bool(turns % 2):
            turns += 1  # so that the last turn is theirs
        for turn in range(turns):
            if turn:
                mine = not mine
            for _ in range(rng.choices((1, 2, 3), (6, 3, 1))[0]):
                when += timedelta(seconds=rng.randint(15, 150))
                guid = send(when, mine, text=_text(rng))
        # Without this, whoever spoke last is often left waiting.
        if rng.random() < reacts:
            send(when + timedelta(seconds=40), not mine,
                 associated_message_type=_favourite(rng, _TAPBACKS),
                 associated_message_guid=guid)


def _group(writer, chat_id, name, handles, times):
    """A burst of group messages from each of times."""
    rng = writer.rng
    for when in times:
        for _ in range(rng.randint(4, 14)):
            when += timedelta(seconds=rng.randint(10, 90))
            mine = rng.random() < .28
            writer.add(
                when, chat_id=chat_id, chat_identifier="chat%d" % chat_id,
                chat_display_name=name, is_group=True,
                chat_participants=handles, is_from_me=mine,
                handle_id=None if mine else rng.choice(handles),
                text=_text(rng), associated_message_type=0,
                associated_message_emoji=None)


def generate(year):
    """(messages, contacts) for an invented year, like one loaded from a Mac."""
    rng = random.Random(year)
    writer = _Writer(rng)
    for chat_id, (_, handle, *habits) in enumerate(PEOPLE, 1):
        _one_on_one(writer, year, chat_id, handle, *habits)
    for chat_id, (name, members, bursts) in enumerate(GROUPS, 101):
        handles = tuple(PEOPLE[i][1] for i in members)
        times = [_moment(rng, year, _DAYTIME) for _ in range(bursts)]
        if chat_id == 101:  # the day everything happened
            times += [datetime(year, 6, 14, hour, 5) for hour in range(10, 23)]
        _group(writer, chat_id, name, handles, times)
    names = {handle_key(person[1]): person[0] for person in PEOPLE}
    parts = {part for person in PEOPLE for part in person[0].split()}
    return writer.messages(), Contacts(names, 1, parts)
