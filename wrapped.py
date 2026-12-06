#!/usr/bin/env python3
"""imessage-wrapped entry point.

Output stays local. It may name people and groups, but never prints message
bodies.
"""
import argparse
import contextlib
import json
import os
import pathlib
import sqlite3
import sys
import unicodedata
import webbrowser
from datetime import datetime

from imw import contacts, db, demo, permissions, render, stats, textutil

# Beside this script, where .gitignore covers it, wherever it is run from.
DEFAULT_OUT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "output", "wrapped.html")
# Kept apart, so that a demo never overwrites your own story.
DEMO_OUT = os.path.join(os.path.dirname(DEFAULT_OUT), "demo.html")

# Exit codes. The macOS app relies on them (macapp/Sources/Backend.swift).
EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_NO_ACCESS = 10  # no Full Disk Access; only with --non-interactive
EXIT_NOT_SET_UP = 11  # no Messages database; only with --non-interactive
EXIT_CANCELLED = 130


def _year(value):
    year = int(value)
    if not 2001 <= year <= 9998:
        raise argparse.ArgumentTypeError("year must be between 2001 and 9998")
    return year


def summarize(year, messages):
    """Build the summary. It must contain nothing but counts and dates."""
    regular = [m for m in messages if not m.is_tapback]
    sent = sum(m.is_from_me for m in regular)
    group = sum(m.is_group for m in regular)
    rows = [
        ("Total messages (excluding Tapbacks)", len(regular)),
        ("Sent", sent),
        ("Received", len(regular) - sent),
        ("Group chats", group),
        ("1-on-1 chats", len(regular) - group),
        ("Decoded from attributedBody",
         sum(m.from_attributed_body for m in regular)),
        ("No text", sum(m.text is None for m in regular)),
        ("Tapbacks (counted separately)", len(messages) - len(regular)),
        ("First message date",
         regular[0].date.date().isoformat() if regular else "-"),
        ("Last message date",
         regular[-1].date.date().isoformat() if regular else "-"),
    ]
    lines = ["iMessage summary for %d (all messages, before filtering)" % year]
    lines += ["  %-37s %s" % (label + ":", value) for label, value in rows]
    return "\n".join(lines)


def contacts_directory(db_path, contacts_path):
    """Which AddressBook directory to read; None means read no contacts."""
    if contacts_path is not None:
        return contacts_path
    # A test database must never be matched against real contacts.
    return None if db_path is not None else contacts.DEFAULT_DIR


def summarize_contacts(book, messages):
    """Counts only: never names, numbers, or emails."""
    handles = {m.handle_id for m in messages if m.handle_id}
    rows = [
        ("Contact databases loaded", book.databases_loaded),
        ("Unique handles", len(handles)),
        ("Handles resolved to names",
         sum(book.lookup(handle) is not None for handle in handles)),
    ]
    lines = ["  %-37s %s" % (label + ":", value) for label, value in rows]
    if not book.databases_loaded:
        lines.append("No contact database could be read; "
                     "numbers will be shown instead.")
    return "\n".join(lines)


def _printable(text):
    """Names come from other people: keep control characters off the screen."""
    return "".join(" " if unicodedata.category(c) == "Cc" else c for c in text)


def _percent(value):
    return "-" if value is None else "%.1f%%" % value


def _numbered(rows, describe):
    if not rows:
        return ["    (none)"]
    return ["    %d. %s" % (number, _printable(describe(row)))
            for number, row in enumerate(rows, 1)]


def _person(row):
    return "%s: %d (%d sent, %d received)" % (
        row.get("name", row.get("label")), row["total"], row["sent"],
        row["received"])


def _award(award):
    if award is None:
        return "no winner"
    return _printable("%s (%s of your chat in this window, score %.2f, z %.2f)"
                      % (award["name"], _percent(award["percent"]),
                         award["score"], award["z"]))


_TIMING_NAMES = {"early_bird_duo": "Early Bird Duo",
                 "three_am_bestie": "3 AM Bestie", None: "neither"}


def _reply(reply):
    if reply is None:
        return "nothing to show"
    if reply["kind"] == "reach_out":
        return _printable("text %s more (%d messages, then %d)" % (
            reply["name"], reply["earlier"], reply["later"]))
    return _printable("%s %s (%d of %d unanswered, average %s, z %.2f)" % (
        "you are fanning" if reply["kind"] == "fanning"
        else "you are fanned by", reply["name"], reply["unanswered"],
        reply["turns"], _percent(reply["average"]), reply["z"]))


def format_stats(year, result):
    """The stats as readable text."""
    totals = result["totals"]
    senders = result["senders"]
    automated, unsaved = senders["automated"], senders["unsaved"]
    initiator = result["initiator"]
    coverage = result["coverage"]
    day = result["busiest_day"]
    excluded = automated["excluded"]

    lines = [
        "",
        "iMessage stats for %d (automated senders %s)"
        % (year, "excluded" if excluded else "included"),
        "  Total: %(total)d (%(sent)d sent, %(received)d received)" % totals,
        "  Automated senders: %d (%d messages %s)" % (
            automated["senders"], automated["messages"],
            "excluded" if excluded else "included"),
        "  Unsaved senders: %d (%d messages included)" % (
            unsaved["senders"], unsaved["messages"]),
        "  Top 1-on-1 contacts:",
    ]
    lines += _numbered(result["top_contacts"], _person)
    lines.append("  Top group chats:")
    lines += _numbered(result["top_groups"], _person)
    lines.append("  Your top emojis:")
    lines += _numbered(result["top_emojis"],
                       lambda r: "%s  %d" % (r["emoji"], r["count"]))
    lines.append("  Your signature words (used %d+ times):"
                 % stats.WORD_MINIMUM_USES)
    lines += _numbered(result["top_words"],
                       lambda r: "%s  %d" % (r["word"], r["count"]))
    lines += [
        "  Early Bird Duo (05:00-09:59): %s"
        % _award(result["awards"]["early_bird_duo"]),
        "  3 AM Bestie (00:00-03:59): %s"
        % _award(result["awards"]["three_am_bestie"]),
        "  Timing award in the story: %s"
        % _TIMING_NAMES[result["timing_award"]],
        "  Reply card: %s" % _reply(result["reply"]),
        "  Conversations you started: %s (%d of %d)" % (
            _percent(initiator["my_percent"]), initiator["started_by_me"],
            initiator["conversations"]),
    ]
    lines += _numbered(
        initiator["top_contacts"],
        lambda r: "%s: %s (%d of %d)" % (
            r["name"], _percent(r["my_percent"]), r["started_by_me"],
            r["conversations"]))
    lines += [
        "  Busiest day: %s" % (
            "-" if day is None else
            "%s (%d messages)" % (day["date"], day["count"])),
        "  Coverage: %s of 1-on-1 messages are with contacts; "
        "%d of your top %d are contacts" % (
            _percent(coverage["percent"]), coverage["top_contacts_resolved"],
            coverage["top_contacts_count"]),
    ]
    return "\n".join(lines)


def write_json(path, result):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def open_story(path):
    url = pathlib.Path(os.path.abspath(path)).as_uri()
    if not webbrowser.open(url):
        print("Could not open a browser; open the file yourself.",
              file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description="iMessage year in review")
    parser.add_argument("--year", type=_year,
                        help="calendar year in local time (default: current; "
                             "with --demo, last year)")
    parser.add_argument("--demo", action="store_true",
                        help="tell a story from invented data; reads nothing "
                             "of yours and needs no Full Disk Access")
    parser.add_argument("--db", metavar="PATH",
                        help="read this database instead (for testing); "
                             "skips the macOS and permission checks")
    parser.add_argument("--contacts", metavar="PATH",
                        help="read this AddressBook directory instead (for "
                             "testing); with --db, real contacts are never "
                             "read")
    parser.add_argument("--include-automated", action="store_true",
                        help="keep short codes, business senders and numbers "
                             "you never replied to in the stats")
    parser.add_argument("--json", metavar="PATH",
                        help="also write the stats to this file; it contains "
                             "names and unsaved numbers or emails")
    parser.add_argument("--exclude", metavar="NAME", action="append",
                        default=[],
                        help="leave this 1-on-1 contact (name or handle, any "
                             "case) out of the stats; may be repeated")
    parser.add_argument("--out", metavar="PATH",
                        help="where to write the HTML story (default: "
                             "output/wrapped.html beside this script, or "
                             "output/demo.html with --demo)")
    parser.add_argument("--no-open", action="store_true",
                        help="do not open the story in a browser")
    parser.add_argument("--non-interactive", action="store_true",
                        help="for other programs: never prompt, open nothing, "
                             "print nothing but errors; needs --out. Exits %d "
                             "without Full Disk Access, %d if Messages is not "
                             "set up, %d on other failures"
                             % (EXIT_NO_ACCESS, EXIT_NOT_SET_UP, EXIT_FAILURE))
    args = parser.parse_args(argv)

    if args.demo and (args.db is not None or args.contacts is not None):
        parser.error("--demo makes its own data; leave out --db and --contacts")
    if args.year is None:
        # A demo shows a whole year.
        args.year = datetime.now().year - (1 if args.demo else 0)
    if args.non_interactive:
        if args.out is None:
            # The default is beside this script, which may be inside an app.
            parser.error("--non-interactive needs --out")
        return _run_quietly(args)
    if args.out is None:
        args.out = DEMO_OUT if args.demo else DEFAULT_OUT
    return _run(args)


def _run_quietly(args):
    """Run without a person watching: the exit code says what happened."""
    args.no_open = True
    try:
        with open(os.devnull, "w", encoding="utf-8") as sink, \
                contextlib.redirect_stdout(sink):
            return _run(args)
    except Exception as error:
        # Only the type: a message or traceback could quote private data.
        print("Unexpected error: %s" % type(error).__name__, file=sys.stderr)
        return EXIT_FAILURE


def _source(args):
    """The database to read."""
    if not args.non_interactive:
        return args.db if args.db is not None else permissions.ensure_access()
    if args.db is not None:
        return permissions.probe(args.db)
    if sys.platform != "darwin":
        raise db.SchemaError("imessage-wrapped only reads Messages on macOS")
    return permissions.probe(permissions.CHAT_DB_PATH)


def _load(args):
    """(messages, contacts) for the year."""
    if args.demo:
        print("Demo: every name and number below is invented.")
        return demo.generate(args.year)
    source = _source(args)
    with db.open_copy(source) as messages_db:
        messages = messages_db.load_messages(args.year)
    return messages, contacts.load(
        contacts_directory(args.db, args.contacts))


def _run(args):
    try:
        messages, book = _load(args)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return EXIT_CANCELLED
    except permissions.AccessDenied:
        print("No Full Disk Access.", file=sys.stderr)
        return EXIT_NO_ACCESS
    except permissions.NotSetUp:
        print("No Messages database found.", file=sys.stderr)
        return EXIT_NOT_SET_UP
    except OSError as error:
        print("Could not copy the database: %s" % error.strerror,
              file=sys.stderr)
        if args.non_interactive and isinstance(error, PermissionError):
            return EXIT_NO_ACCESS
        return EXIT_FAILURE
    except (sqlite3.Error, db.SchemaError) as error:
        print("Could not read the database: %s" % error, file=sys.stderr)
        return EXIT_FAILURE

    print(summarize(args.year, messages))
    print(summarize_contacts(book, messages))
    _, unmatched = stats.find_excluded(messages, book, args.exclude)
    for entry in unmatched:
        # A typo here would otherwise leave someone in a page meant to be seen.
        print("Warning: --exclude %s matched no 1-on-1 contact in %d."
              % (_printable(entry), args.year), file=sys.stderr)
    dictionary = textutil.load_dictionary()
    if dictionary is None:
        print("No system dictionary: group chat names are not filtered from "
              "signature words.")
    result = stats.compute_stats(
        messages, book, args.include_automated, args.exclude, dictionary)
    print(format_stats(args.year, result))
    if args.json is not None:
        try:
            write_json(args.json, result)
        except OSError as error:
            print("Could not write the JSON file: %s" % error.strerror,
                  file=sys.stderr)
            return EXIT_FAILURE
    try:
        render.write_html(args.out, args.year, result)
    except OSError as error:
        print("Could not write the HTML file: %s" % error.strerror,
              file=sys.stderr)
        return EXIT_FAILURE
    print("\nStory written to %s" % _printable(args.out))
    if not args.no_open:
        open_story(args.out)
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
