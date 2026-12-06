"""Year-in-review statistics: pure functions over loaded messages.

The result is JSON-serializable. It holds names, handles of unsaved senders,
group labels, and single words and emojis, but never message bodies.
"""
import unicodedata
from bisect import bisect_left
from collections import Counter
from datetime import timedelta
from fractions import Fraction

from .classify import AUTOMATED, CONTACT, UNSAVED, classify_handles, counterpart
from .contacts import Contacts
from .textutil import (NameFilter, extract_emojis, extract_words, is_ordinary,
                       is_tapback_text, name_tokens)

TOP = 5
CONVERSATION_GAP = timedelta(hours=6)
# award name: local hours, end excluded
AWARD_WINDOWS = {
    "early_bird_duo": range(5, 10),
    "three_am_bestie": range(0, 4),
}
AWARD_MINIMUM_MESSAGES = 100
AWARD_MINIMUM_IN_WINDOW = 20
# A turn is answered if the other side says or reacts something within this.
REPLY_WINDOW = timedelta(hours=12)
REPLY_MINIMUM_MESSAGES = 100
REPLY_MINIMUM_TURNS = 20
REPLY_MINIMUM_UNANSWERED = 5
REPLY_MINIMUM_Z = 2
# direction: whether the turns that wait for an answer are mine
REPLY_DIRECTIONS = (("fanning", False), ("fanned", True))
# The fallback: a top contact whose messages fell off in the second half.
DROP_PEOPLE = 20
DROP_MINIMUM_EARLIER = 50
TAPBACK_EMOJIS = {
    2000: "❤️", 2001: "👍", 2002: "👎", 2003: "😂", 2004: "‼️", 2005: "❓",
}
CUSTOM_TAPBACK = 2006
STICKER_TAPBACK = 2007
REMOVAL_OFFSET = 1000
UNNAMED_GROUP = "Unnamed group"
GROUP_NAMES_SHOWN = 3
WORD_MINIMUM_USES = 5
ATTACHMENT_MARK = "\ufffc"  # stands in a message's text where a file is


def percent(part, whole):
    return round(100.0 * part / whole, 1) if whole else None


def _sort_key(name):
    return name.casefold(), name


def _person_key(handle, book):
    """What makes two handles one person: the name they resolve to."""
    name = book.lookup(handle)
    return name is not None, handle if name is None else name


class Person:
    """One 1-on-1 contact: every handle that resolves to the same name."""

    def __init__(self, name, resolved):
        self.name = name
        self.resolved = resolved
        self.kinds = set()
        self.messages = []  # real messages, oldest first
        self.conversations = 0
        self.started_by_me = 0

    @property
    def kind(self):
        for kind in (CONTACT, UNSAVED):
            if kind in self.kinds:
                return kind
        return AUTOMATED

    @property
    def sent(self):
        return sum(m.is_from_me for m in self.messages)

    def count_conversations(self):
        previous = None
        for message in self.messages:
            if previous is None or message.date - previous >= CONVERSATION_GAP:
                self.conversations += 1
                self.started_by_me += message.is_from_me
            previous = message.date

    def rank(self):
        return (-len(self.messages), _sort_key(self.name), not self.resolved)


def people_from(messages, book, kinds):
    """Group real 1-on-1 messages by person, best ranked first.

    Messages whose other party is unknown belong to nobody.
    """
    people = {}
    for message in messages:
        if message.is_group or message.is_tapback:
            continue
        handle = counterpart(message)
        if handle is None:
            continue
        key = _person_key(handle, book)
        person = people.get(key)
        if person is None:
            person = people[key] = Person(key[1], key[0])
        person.kinds.add(kinds[handle])
        person.messages.append(message)
    for person in people.values():
        person.count_conversations()
    return sorted(people.values(), key=Person.rank)


def totals(real):
    sent = sum(m.is_from_me for m in real)
    return {"total": len(real), "sent": sent, "received": len(real) - sent}


def top_contacts(people):
    return [{
        "name": p.name,
        "kind": p.kind,
        "total": len(p.messages),
        "sent": p.sent,
        "received": len(p.messages) - p.sent,
    } for p in people[:TOP]]


def group_label(messages, book):
    """The display name, else up to three participant names plus "+N"."""
    name = (messages[0].chat_display_name or "").strip()
    if name:
        return name
    handles = {h for m in messages for h in m.chat_participants}
    if not handles:
        handles = {m.handle_id for m in messages
                   if m.handle_id and not m.is_from_me}
    members = set()
    for handle in handles:
        name = book.lookup(handle)
        members.add((name is None, handle if name is None else name))
    if not members:
        return UNNAMED_GROUP
    names = [name for _, name in sorted(
        members, key=lambda m: (m[0], _sort_key(m[1])))]
    label = ", ".join(names[:GROUP_NAMES_SHOWN])
    if len(names) > GROUP_NAMES_SHOWN:
        label += " +%d" % (len(names) - GROUP_NAMES_SHOWN)
    return label


def top_groups(real, book):
    chats = {}
    for message in real:
        if message.is_group:
            chats.setdefault(message.chat_id, []).append(message)
    rows = []
    for chat_id, messages in chats.items():
        sent = sum(m.is_from_me for m in messages)
        label = group_label(messages, book)
        rows.append(((-len(messages), _sort_key(label), chat_id), {
            "label": label,
            "total": len(messages),
            "sent": sent,
            "received": len(messages) - sent,
        }))
    return [row for _, row in sorted(rows, key=lambda r: r[0])[:TOP]]


def my_tapback_emojis(messages):
    """Emojis of my Tapbacks that were not later removed.

    messages must be oldest first. A removal cancels my latest matching
    Tapback on the same target; with no match it does nothing.
    """
    standing = []  # (type, target, emojis), None once removed
    by_target = {}
    for message in messages:
        if not (message.is_from_me and message.is_tapback):
            continue
        kind = message.associated_message_type
        removal = kind >= 2000 + REMOVAL_OFFSET
        if removal:
            kind -= REMOVAL_OFFSET
        if kind == STICKER_TAPBACK:
            continue
        if kind == CUSTOM_TAPBACK:
            emojis = extract_emojis(message.associated_message_emoji or "")
        elif kind in TAPBACK_EMOJIS:
            emojis = [TAPBACK_EMOJIS[kind]]
        else:
            continue
        target = message.associated_message_guid
        earlier = by_target.setdefault((kind, target), [])
        if not removal:
            earlier.append(len(standing))
            standing.append(emojis)
        elif target is not None:
            for position in reversed(range(len(earlier))):
                # A removal that names no emoji matches any custom one.
                if not emojis or standing[earlier[position]] == emojis:
                    standing[earlier.pop(position)] = None
                    break
    return [emoji for emojis in standing if emojis for emoji in emojis]


def _ranked(counts, field):
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return [{field: value, "count": count} for value, count in ordered[:TOP]]


def _my_texts(real):
    return (m.text for m in real
            if m.is_from_me and m.text and not is_tapback_text(m.text))


def top_emojis(messages, real):
    counts = Counter(my_tapback_emojis(messages))
    for text in _my_texts(real):
        counts.update(extract_emojis(text))
    return _ranked(counts, "emoji")


def name_filter(messages, book, dictionary=None):
    """The words to keep out of signature words because they are names.

    Every part of every contact name counts. Group chat names are only used
    with a dictionary, and only for their words that are not in it, so that
    "school" or "squad" can still be signature words.
    """
    tokens = set()
    for part in book.name_parts:
        tokens |= name_tokens(part)
    if dictionary is not None:
        for name in {m.chat_display_name for m in messages if m.is_group}:
            tokens.update(token for token in name_tokens(name)
                          if not is_ordinary(token, dictionary))
    return NameFilter(tokens)


def top_words(real, names=()):
    """My most used words, leaving out those that are in names."""
    counts = Counter()
    for text in _my_texts(real):
        counts.update(extract_words(text))
    return _ranked({
        word: count for word, count in counts.items()
        if count >= WORD_MINIMUM_USES and word not in names}, "word")


def writing(real):
    """How I write, in numbers only.

    A word is a run of characters between spaces with a letter or digit in it.
    Messages without any text, such as a bare photo, count towards neither the
    average nor the emoji share, but do count towards the most active hour (of
    day, the earliest on a tie).
    """
    texts = [text for text in (
        t.replace(ATTACHMENT_MARK, " ") for t in _my_texts(real))
        if text.strip()]
    words = sum(any(c.isalnum() for c in part)
                for text in texts for part in text.split())
    hours = Counter(
        m.date.hour for m in real
        if m.is_from_me and not (m.text and is_tapback_text(m.text)))
    return {
        "words_per_message": round(words / len(texts), 1) if texts else None,
        "emoji_percent": percent(
            sum(bool(extract_emojis(text)) for text in texts), len(texts)),
        "active_hour": min(hours, key=lambda h: (-hours[h], h))
        if hours else None,
    }


def concentration(people):
    """How much of the 1-on-1 messaging goes to the busiest chats, and how many
    people I sent anything to. people must be ranked, busiest first."""
    messages = sum(len(p.messages) for p in people)

    def share(count):
        return percent(sum(len(p.messages) for p in people[:count]), messages)

    return {
        "people_texted": sum(p.sent > 0 for p in people),
        "top1_percent": share(1),
        "top5_percent": share(TOP),
    }


def group_overview(real, rows):
    """Group chats as a whole. rows is top_groups(), for my share of the first."""
    chats = [m.chat_id for m in real if m.is_group]
    return {
        "percent": percent(len(chats), len(real)),
        "active": len(set(chats)),
        "top_my_percent": percent(rows[0]["sent"], rows[0]["total"])
        if rows else None,
    }


def daily_average(real, newest):
    """Messages a day, over the days from 1 January to that of the newest
    message; None without messages."""
    if not real:
        return None
    return round(len(real) / newest.timetuple().tm_yday, 3)


def z_squared(count, total, part, whole):
    """z * z for count out of total, where part / whole is expected; None unless
    z is above zero.

    z = (c - n*p) / sqrt(n*p*(1-p)). Its square is kept as an exact fraction,
    so that ties and thresholds are never decided by rounding.
    """
    excess = count * whole - total * part
    if not 0 < part < whole or excess <= 0:
        return None
    return Fraction(excess * excess, total * part * (whole - part))


def _z(squared):
    return round(float(squared) ** .5, 2)


def _duo_winner(people, one_on_one, hours):
    """(order, award) for the contact with the highest z in a window, or None.

    A lower order is a stronger winner, in this window or in another.
    """
    overall = sum(m.date.hour in hours for m in one_on_one)
    candidates = []
    for person in people:
        count = len(person.messages)
        inside = sum(m.date.hour in hours for m in person.messages)
        if count < AWARD_MINIMUM_MESSAGES or inside < AWARD_MINIMUM_IN_WINDOW:
            continue
        # Integers, so that a score of exactly 1 is never rounded above it.
        numerator, denominator = inside * len(one_on_one), count * overall
        if numerator <= denominator:
            continue
        squared = z_squared(inside, count, overall, len(one_on_one))
        if squared is None:  # every message of the year is in the window
            continue
        candidates.append((
            (-squared, -inside, _sort_key(person.name), not person.resolved), {
                "name": person.name,
                "percent": percent(inside, count),
                "score": round(numerator / denominator, 2),
                "z": _z(squared),
            }))
    return min(candidates, key=lambda c: c[0]) if candidates else None


def timing_awards(people, one_on_one):
    """({award: winner or None}, the one award to show or None).

    Each window goes to the eligible contact with the highest z; the story
    shows the window whose winner's z is higher. An exact tie goes to the one
    with more messages in its window, then to the first window.
    """
    winners = {name: _duo_winner(people, one_on_one, hours)
               for name, hours in AWARD_WINDOWS.items()}
    found = [(won[0][:2], position, name)
             for position, (name, won) in enumerate(winners.items()) if won]
    return ({name: won[1] if won else None for name, won in winners.items()},
            min(found)[2] if found else None)


def _turns(person, tapbacks, newest):
    """(is_from_me, answered) for each of a person's turns old enough to judge.

    A turn is a run of messages from one side. It is answered if the other side
    sends a message or a Tapback within REPLY_WINDOW after its last message.
    tapbacks maps is_from_me to the sorted times of that side's Tapbacks.
    """
    messages = person.messages
    for i, last in enumerate(messages):
        following = messages[i + 1] if i + 1 < len(messages) else None
        if following is not None and following.is_from_me == last.is_from_me:
            continue
        if newest - last.date < REPLY_WINDOW:
            continue  # there may still be an answer to come
        deadline = last.date + REPLY_WINDOW
        answered = following is not None and following.date <= deadline
        if not answered:
            times = tapbacks.get(not last.is_from_me, ())
            at = bisect_left(times, last.date)
            answered = at < len(times) and times[at] <= deadline
        yield last.is_from_me, answered


def _tapback_times(messages, book):
    """{person key: {is_from_me: sorted times}} of 1-on-1 Tapbacks given."""
    found = {}
    for message in messages:
        # Removing a Tapback (3000 and up) is not an answer.
        if (message.is_group or not message.is_tapback
                or message.associated_message_type >= 2000 + REMOVAL_OFFSET):
            continue
        handle = counterpart(message)
        if handle is not None:
            sides = found.setdefault(_person_key(handle, book), {})
            sides.setdefault(message.is_from_me, []).append(message.date)
    for sides in found.values():
        for times in sides.values():
            times.sort()
    return found


def fan_award(people, tapbacks, newest):
    """The most unusual pile of unanswered turns, in either direction, or None.

    "fanning": turns of theirs that I did not answer. "fanned": turns of mine
    that they did not. Each contact is scored by z against the unanswered rate
    of all contacts in the same direction.
    """
    overall = {direction: [0, 0] for direction, _ in REPLY_DIRECTIONS}
    tallies = []
    for person in people:
        turns = list(_turns(
            person, tapbacks.get((person.resolved, person.name), {}), newest))
        for direction, mine in REPLY_DIRECTIONS:
            answers = [answered for from_me, answered in turns
                       if from_me == mine]
            unanswered = len(answers) - sum(answers)
            overall[direction][0] += unanswered
            overall[direction][1] += len(answers)
            tallies.append((person, direction, unanswered, len(answers)))
    candidates = []
    for person, direction, unanswered, turns in tallies:
        if (len(person.messages) < REPLY_MINIMUM_MESSAGES
                or turns < REPLY_MINIMUM_TURNS
                or unanswered < REPLY_MINIMUM_UNANSWERED):
            continue
        part, whole = overall[direction]
        squared = z_squared(unanswered, turns, part, whole)
        if squared is None or squared < REPLY_MINIMUM_Z ** 2:
            continue
        candidates.append((
            (-squared, -unanswered, _sort_key(person.name),
             not person.resolved, direction != "fanning"), {
                "kind": direction,
                "name": person.name,
                "unanswered": unanswered,
                "turns": turns,
                "percent": percent(unanswered, turns),
                "average": percent(part, whole),
                "z": _z(squared),
            }))
    return min(candidates, key=lambda c: c[0])[1] if candidates else None


def drop_off(people, newest):
    """The top contact whose messages fell the most from the first half of the
    elapsed year to the second, by at least half, or None.

    The elapsed year runs from 1 January to the newest message.
    """
    start = newest.replace(
        month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    middle = start + (newest - start) / 2
    candidates = []
    for person in people[:DROP_PEOPLE]:
        earlier = sum(m.date < middle for m in person.messages)
        later = len(person.messages) - earlier
        if earlier < DROP_MINIMUM_EARLIER or later * 2 > earlier:
            continue
        candidates.append((
            (later - earlier, Fraction(later, earlier),
             _sort_key(person.name), not person.resolved), {
                "kind": "reach_out",
                "name": person.name,
                "earlier": earlier,
                "later": later,
            }))
    return min(candidates, key=lambda c: c[0])[1] if candidates else None


def reply_card(people, messages, book, newest):
    """What the reply card says, or None. Automated senders, which expect no
    answer, take no part."""
    people = [p for p in people if p.kind != AUTOMATED]
    if not people:
        return None
    return (fan_award(people, _tapback_times(messages, book), newest)
            or drop_off(people, newest))


def initiator(people):
    conversations = sum(p.conversations for p in people)
    mine = sum(p.started_by_me for p in people)
    return {
        "conversations": conversations,
        "started_by_me": mine,
        "my_percent": percent(mine, conversations),
        "top_contacts": [{
            "name": p.name,
            "conversations": p.conversations,
            "started_by_me": p.started_by_me,
            "my_percent": percent(p.started_by_me, p.conversations),
        } for p in people[:TOP]],
    }


def busiest_day(real):
    days = Counter(m.date.date() for m in real)
    if not days:
        return None
    day, count = min(days.items(), key=lambda item: (-item[1], item[0]))
    return {"date": day.isoformat(), "count": count}


def coverage(people, one_on_one, book, kinds):
    covered = 0
    for message in one_on_one:
        covered += kinds.get(counterpart(message)) == CONTACT
    top = people[:TOP]
    return {
        "percent": percent(covered, len(one_on_one)),
        "top_contacts_resolved": sum(p.kind == CONTACT for p in top),
        "top_contacts_count": len(top),
    }


def sender_report(real, kinds, include_automated):
    """How many handles with real messages are automated or unsaved."""
    counts = Counter(
        counterpart(m) for m in real if not m.is_group)
    report = {}
    for kind in (AUTOMATED, UNSAVED):
        handles = [h for h in counts if kinds.get(h) == kind]
        report[kind] = {
            "senders": len(handles),
            "messages": sum(counts[h] for h in handles),
        }
    report[AUTOMATED]["excluded"] = not include_automated
    return report


def _fold(text):
    return unicodedata.normalize("NFC", text.strip()).casefold()


def find_excluded(messages, book, exclude):
    """Match exclusions against 1-on-1 contacts.

    Each entry of exclude is a contact name or a handle, ignoring case. A match
    removes the whole contact: every handle that resolves to the same name.
    Returns (excluded handles, entries that matched nothing).
    """
    wanted = {_fold(entry): entry for entry in exclude}
    if not wanted:
        return frozenset(), []
    handles = {counterpart(m) for m in messages if not m.is_group} - {None}
    names = {handle: book.lookup(handle) for handle in handles}
    matched = set()
    people = set()
    for handle, name in names.items():
        keys = {_fold(handle)}
        if name is not None:
            keys.add(_fold(name))
        found = keys & wanted.keys()
        if found:
            matched |= found
            people.add((handle, name))
    excluded = {handle for handle, _ in people}
    excluded_names = {name for _, name in people if name is not None}
    excluded |= {h for h, name in names.items() if name in excluded_names}
    unmatched = [entry for key, entry in wanted.items() if key not in matched]
    return frozenset(excluded), unmatched


def compute_stats(messages, book=None, include_automated=False, exclude=(),
                  dictionary=None):
    """All statistics for the loaded messages (normally one year).

    exclude names 1-on-1 contacts to leave out entirely; group chats stay.
    dictionary is a set of ordinary words; see name_filter.
    """
    book = book if book is not None else Contacts()
    messages = sorted(messages, key=lambda m: (m.date, m.rowid))
    names = name_filter(messages, book, dictionary)
    # How far the data reaches, whoever the newest message is from.
    newest = messages[-1].date if messages else None
    excluded, _ = find_excluded(messages, book, exclude)
    if excluded:
        messages = [m for m in messages
                    if m.is_group or counterpart(m) not in excluded]
    kinds = classify_handles(messages, book)
    senders = sender_report(
        [m for m in messages if not m.is_tapback], kinds, include_automated)
    if not include_automated:
        # Tapbacks in automated chats go too. Group chats are never dropped.
        messages = [
            m for m in messages
            if m.is_group or kinds.get(counterpart(m)) != AUTOMATED]
    real = [m for m in messages if not m.is_tapback]
    one_on_one = [m for m in real if not m.is_group]
    people = people_from(one_on_one, book, kinds)
    awards, timing = timing_awards(people, one_on_one)
    groups = top_groups(real, book)
    return {
        "totals": totals(real),
        "daily_average": daily_average(real, newest),
        "top_contacts": top_contacts(people),
        "concentration": concentration(people),
        "top_groups": groups,
        "group_overview": group_overview(real, groups),
        "top_emojis": top_emojis(messages, real),
        "top_words": top_words(real, names),
        "writing": writing(real),
        "awards": awards,
        "timing_award": timing,
        "reply": reply_card(people, messages, book, newest),
        "initiator": initiator(people),
        "busiest_day": busiest_day(real),
        "coverage": coverage(people, one_on_one, book, kinds),
        "senders": senders,
    }
