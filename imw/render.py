"""Render the stats as one self-contained HTML story.

The page makes no network requests. The stats are embedded as JSON, and the
script in the template draws them using text nodes only.
"""
import json
import os

from . import verdicts

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE_PATH = os.path.join(HERE, "template.html")
SOUNDTRACK_PATH = os.path.join(HERE, "soundtrack.js")
SOUNDTRACK_MARK = "/*__SOUNDTRACK__*/\n"
SHARE_PATH = os.path.join(HERE, "share.js")
SHARE_MARK = "/*__SHARE__*/\n"
YEAR_MARK = "__YEAR__"
DATA_MARK = "__DATA_JSON__"


def card_ids(result):
    """The cards to show, in order. Cards with nothing to say are left out."""
    total = result["totals"]["total"]
    timing = result["timing_award"]
    candidates = (
        ("intro", True),
        ("total", total),
        ("contacts", result["top_contacts"]),
        ("groups", result["top_groups"]),
        ("emojis", result["top_emojis"]),
        ("words", result["top_words"]),
        ("style", result["writing"]["words_per_message"] is not None),
        ("early_bird", timing == "early_bird_duo"),
        ("three_am", timing == "three_am_bestie"),
        ("reply", result["reply"]),
        ("initiator", result["initiator"]["conversations"]),
        ("busiest_day", result["busiest_day"]),
        ("summary", total),
    )
    return [card for card, data in candidates if data]


def _only(row, *keys):
    """A row with nothing but keys; None for no row."""
    return {key: row[key] for key in keys} if row else None


def without_names(result):
    """The stats the story is made of while names are hidden.

    Built up from counts, dates and emojis only, so that no name, number, email
    or signature word can slip through.
    """
    contacts, groups = result["top_contacts"], result["top_groups"]
    reply = result["reply"]
    if reply:
        reply = _only(reply, *(
            ("kind", "earlier", "later") if reply["kind"] == "reach_out"
            else ("kind", "unanswered", "turns", "percent", "average")))
    return {
        "totals": _only(result["totals"], "total", "sent", "received"),
        "daily_average": result["daily_average"],
        "top_chat": _only(contacts[0] if contacts else None,
                          "total", "sent", "received"),
        "concentration": _only(result["concentration"], "people_texted",
                               "top1_percent", "top5_percent"),
        "top_group": _only(groups[0] if groups else None, "total"),
        "group_overview": _only(result["group_overview"], "percent", "active",
                                "top_my_percent"),
        "top_emojis": [_only(row, "emoji", "count")
                       for row in result["top_emojis"]],
        "writing": _only(result["writing"], "words_per_message",
                         "emoji_percent", "active_hour"),
        "awards": {name: _only(winner, "percent", "score")
                   for name, winner in result["awards"].items()},
        "timing_award": result["timing_award"],
        "reply": reply,
        "initiator": _only(result["initiator"], "conversations",
                           "started_by_me", "my_percent"),
        "busiest_day": _only(result["busiest_day"], "date", "count"),
    }


def embed_json(data):
    """JSON that is safe inside a <script> element.

    "<", ">" and "&" only occur inside JSON strings, where a \\u escape means
    the same thing, so no text can close the element or open a comment.
    Non-ASCII output is escaped too, which covers U+2028 and lone surrogates.
    """
    text = json.dumps(data, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":"))
    for char in "<>&":
        text = text.replace(char, "\\u%04x" % ord(char))
    return text


def render_html(year, result):
    with open(TEMPLATE_PATH, encoding="utf-8") as handle:
        page = handle.read()
    for mark, path in ((SOUNDTRACK_MARK, SOUNDTRACK_PATH),
                       (SHARE_MARK, SHARE_PATH)):
        with open(path, encoding="utf-8") as handle:
            page = page.replace(mark, handle.read())
    hidden = without_names(result)
    data = {"year": year, "cards": card_ids(result),
            "copy": verdicts.story_copy(year, result), "stats": result,
            # What the story and its pictures say while names are hidden. A card
            # without a line here is skipped then.
            "hidden": {"copy": verdicts.nameless_copy(year, result, hidden),
                       "stats": hidden}}
    # The data goes in last, so nothing inside it is treated as a placeholder.
    page = page.replace(YEAR_MARK, "%d" % year)
    return page.replace(DATA_MARK, embed_json(data))


def write_html(path, year, result):
    """Write the story to path, creating its directory if needed."""
    page = render_html(year, result)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(page)
