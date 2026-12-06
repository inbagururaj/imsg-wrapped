# imessage-wrapped

A year-in-review for your macOS iMessage history, made entirely on your own Mac.
It reads your Messages database and writes one HTML file: an animated,
auto-playing story with your totals, top chats, emojis and words, a few awards,
an original soundtrack, and pictures of each card to share.

Python 3.9+, standard library only. No accounts, no servers, no network calls.

## Download

A free Mac app for macOS 13 or later, on Apple silicon or Intel.
**[Download the latest release](https://github.com/inbagururaj/imsg-wrapped/releases/latest)**
and get `iMessage-Wrapped.zip`.

1. **Unzip it:** double-click the downloaded file. (Safari may already have done
   this.)
2. **Move it:** drag **iMessage Wrapped** into your **Applications** folder.
3. **Open it.** macOS will warn that it cannot verify the app. Click **Done** (or
   **Cancel**), not **Move to Trash**.
4. **Allow it:** open **System Settings > Privacy & Security**, scroll down, and
   click **Open Anyway** beside the message about iMessage Wrapped. Confirm with
   your password or Touch ID. The button only stays for about an hour; if it is
   gone, repeat step 3.
5. **If asked, install Command Line Tools** (free, from Apple): follow the steps
   on the app's screen, then press **Try Again**.
6. **Give it Full Disk Access** so it can read your messages: in **System
   Settings > Privacy & Security > Full Disk Access**, switch on **iMessage
   Wrapped** (add it with **+** if it is not listed). Press **Try Again**; if it
   still cannot read, quit the app and open it again.
7. **Turn Full Disk Access off again** when you are done, in the same place.

### Why macOS warns you

**This app is not notarized by Apple.** Notarizing needs a paid Apple developer
account, which this free project does not have. So Apple has not checked this
download, and macOS cannot tell who made it. The app is signed only "ad hoc",
which lets macOS detect damage but identifies nobody. Open it only if you got it
from the releases page above and you trust it. All of the
[source code is here](https://github.com/inbagururaj/imsg-wrapped), and you can
[build the app yourself](#macos-app) instead.

Because the signature identifies only one exact build, after installing a newer
version you may need to remove the old entry from Full Disk Access and add the
app again.

### What was and was not tested

Tested for version 1.0.0, on one Apple silicon Mac with macOS 26.6:

- the automated tests, on invented data;
- a debug build of the app, on invented data, including its screens for missing
  access, missing Messages data and missing Python, each simulated;
- that the release zip unzips and passes `codesign --verify`.

**Not tested:** opening the downloaded release app itself, including the macOS
warning, **Open Anyway** and Full Disk Access steps above; Intel Macs (that part
of the app is built but has never been run); macOS 13, 14 or 15; and installing
the Command Line Tools on a Mac that lacks them. Exact wording in macOS may
differ between versions.

## Screenshots

All of these are from `--demo`: every name and number in them is invented.

| | | |
| --- | --- | --- |
| ![Opening card](docs/demo-intro.png) | ![Top 1-on-1 chats](docs/demo-contacts.png) | ![Early Bird Duo award](docs/demo-early-bird.png) |
| ![Reply card](docs/demo-reply.png) | ![Last card](docs/demo-summary.png) | ![Last card with names hidden](docs/demo-summary-names-hidden.png) |

## Requirements

- macOS (the macOS app needs macOS 13 or later).
- Apple's Command Line Developer Tools, or Xcode, which provide `python3`:

      xcode-select --install

- Full Disk Access, to read your own messages (not for the demo).

## Try it with invented data

    git clone https://github.com/inbagururaj/imsg-wrapped.git
    cd imsg-wrapped
    python3 wrapped.py --demo

The demo's data is generated in memory. It never opens your messages or
contacts, needs no Full Disk Access, and writes `output/demo.html`. It tells the story of last year
unless you give `--year`.

## Run it on your messages

1. macOS protects the Messages database. Open **System Settings > Privacy &
   Security > Full Disk Access** and switch it on for the terminal app you will
   use (add it with **+** if it is not listed).
2. Quit that terminal app completely and open it again.
3. Run:

       python3 wrapped.py                 # the current year
       python3 wrapped.py --year 2025

4. **Turn Full Disk Access off again** when you are done: the same settings pane,
   switch your terminal app off, then quit and reopen it. While it is on,
   everything you run in that terminal can read your messages, mail and other
   protected files. The story you made keeps working without it.

### Options

    python3 wrapped.py --demo                     # invented data
    python3 wrapped.py --year 2025                # another year
    python3 wrapped.py --db PATH                  # another database; skips macOS/permission checks
    python3 wrapped.py --db PATH --contacts DIR   # plus a test AddressBook directory
    python3 wrapped.py --include-automated        # keep automated senders
    python3 wrapped.py --json PATH                # also write the stats as JSON
    python3 wrapped.py --exclude NAME             # leave a contact out; repeatable
    python3 wrapped.py --out PATH                 # write the story somewhere else
    python3 wrapped.py --no-open                  # do not open it in a browser
    python3 wrapped.py --non-interactive --out PATH   # for other programs

Contact names come from the AddressBook databases in
`~/Library/Application Support/AddressBook/`. With `--db`, real contacts are
never read. If none can be read, the program carries on without names.

`--exclude` takes a contact name or a handle, ignoring case, and removes that
person's 1-on-1 chats (all their handles) from the stats and the story. Their
messages in group chats stay, and they can still appear in the label of an
unnamed group. A warning is printed if nothing matches. The first, unfiltered
summary still counts everything.

`--non-interactive` never prompts, opens nothing and prints only errors. It exits
0 on success, 10 without Full Disk Access, 11 if Messages is not set up (no
database), 2 for bad arguments and 1 for any other failure.

## macOS app

Instead of [downloading](#download) it, you can build the app yourself:

    bash macapp/build.sh            # build/iMessage Wrapped.app
    open "build/iMessage Wrapped.app"

Either way it is **not notarized** by Apple. A build of your own is for the Mac
that built it.

It needs the Command Line Developer Tools (or Xcode) both to build and to run,
because it uses `/usr/bin/python3`. It shows the story in a 9:16 window;
Command-R regenerates it. The story is written to a private temporary folder
that is deleted on quit.

The app needs its own Full Disk Access, in the same settings pane. If it still
cannot read after you switch it on, quit and reopen it. Switch it off again when
you are done.

The build signs with an "Apple Development" identity if you have one, and ad hoc
otherwise. An ad hoc signature identifies only that exact build, so after
rebuilding you may have to remove the app from Full Disk Access and add it again.

## Privacy

- Everything happens on your Mac. The program makes no network requests, and the
  story's content security policy forbids the page from loading anything.
- Each database is copied to a temporary directory, only the copy is opened, and
  the copy is deleted after use. A forced kill can leave it behind.
- Output never includes message bodies. It does include single words and emojis
  counted from the messages you sent.
- **`wrapped.html` contains names.** It holds contact and group names, the
  numbers or emails of unsaved senders, your most used words and emojis, and your
  counts and dates. The "Hide names" box changes only what is shown and exported:
  the names are still inside the file. **Share pictures, never the HTML file.**
- The terminal output and a `--json` file contain the same kind of information.
- `output/` is ignored by git. Delete the files there when you no longer want
  them.

## Story

Each run writes `output/wrapped.html` (beside `wrapped.py`; a demo writes
`output/demo.html`) and opens it in your browser. It is a single file that makes
no network requests. Cards with nothing to show are left out.

The story waits on "Tap to start" (a click, Space, Enter or an arrow key), then
plays by itself, ten seconds a card (2.5 for the intro), and stops on the last one with a Replay
button. Click the right or left side, swipe, use the arrow keys, or pick a
progress bar to move between cards. Press and hold, or press Space, to pause; it
also pauses while its window is hidden. If your system asks for reduced motion,
nothing moves, but the progress bars fill and the cards still advance.

Cards with a winner hold it back: a teaser headline, a countdown from fifth to
second place, a build-up, and only then first place with the real headline. The
timing award, the reply card and the busiest day likewise name their winner or
date last. With reduced motion the finished card is shown at once.

### Sharing

Every card has a share button (bottom left), and the last card has the controls
under it: **Copy image**, **Save PNG** and **Share**. The picture is a 1080 x
1920 PNG drawn in the page from the card's own colors and finished content. The
story and music wait while the share menu or a dialog is open.

The **Hide names** checkbox on the last card changes the whole story and every
picture; "Names hidden" shows beside it while it is on. It is off each time the
page loads, and Replay turns it off. While it is on, nothing shown or exported
names a contact or group, or gives a number, email or signature word. The
signature words card is skipped, and name-free numbers take the place of the
rest:

| Card | While names are hidden |
| --- | --- |
| Top 1-on-1 chats | the shares of your top one and top five, how many people you texted, sent and received in the top chat |
| Top group chats | groups' share of all messages, active groups, the top group's count and your share of it |
| Timing award | the percentage and the multiple |
| Reply card | the unanswered rate against your average, or the two half-year counts |
| Conversations started | your percentage, and the counts behind it |
| Last card | total, sent, received, daily average, top chat's and top group's counts, top emoji, texted first, busiest day |

Dates, counts and emojis stay, so look at a picture before posting it. The HTML
file itself still holds the names either way; share pictures, not the file.

In a browser, Copy image and Share appear only where the browser supports them;
Save PNG always works. In the macOS app the three go to the clipboard, a save
panel and the system share menu. The page can ask the app for nothing else: the
app accepts only a 1080 x 1920 PNG of at most 12 MB with one of those three
actions, and deletes the temporary file it makes for sharing.

### Sound

The soundtrack is original music synthesized in the page with the Web Audio API
(`imw/soundtrack.js`): no audio files, libraries or network. Each card has its
own variation, the night award a calmer one, and accents follow what appears on
screen. Skipping sounds like tape winding forward or back. Pausing, holding or
hiding the window silences it, and it resumes in step. Mute with the button in
the corner or the M key. In a browser without Web Audio the story plays silently.

Headlines and one-line verdicts are picked from your numbers by fixed rules
(`imw/verdicts.py`); a short form of a name is used in a headline only when it
fits. Names themselves are never changed.

## How the numbers work

Before the stats, the program prints a summary of all messages, unfiltered. The
stats cover totals, top contacts and groups, your top emojis and words, your
texting style, two time-of-day awards, a reply card, who starts conversations,
your busiest day, and how much of your 1-on-1 messaging is with saved contacts.
Tapbacks never count as messages. A year is a calendar year, and all times are in
this Mac's current time zone.

### Timing awards

Early Bird Duo (05:00-09:59) and 3 AM Bestie (00:00-03:59) each go to a 1-on-1
chat with at least 100 messages, at least 20 of them in the window, and more than
the usual share there. Chats are compared by `z = (c - n*p) / sqrt(n*p*(1-p))`:
`c` of their `n` messages are in the window, and `p` is the share of all your
1-on-1 messages that are. The story shows only the one with the higher z.

Limits: z ranks how unusual a share is, so a busy chat can beat a quieter one
with a higher percentage. It treats messages as independent, which they are not,
and picks the most extreme of many chats, so it is no test of significance. If
you changed time zones during the year, earlier messages are placed by today's.

### Reply card and the 12-hour rule

A turn is a run of messages from one side of a 1-on-1 chat. It is answered if the
other side sends a message or a Tapback within 12 hours of its last message.
Turns less than 12 hours older than the newest message are left out. A chat
qualifies in a direction (you not answering them, or them not answering you) with
at least 100 messages, 20 such turns and 5 unanswered ones. The same z, with `p`
the unanswered rate of everyone in that direction, picks the highest of either
direction, and it is shown only if it is at least 2. Automated senders take no
part, even with `--include-automated`.

If nobody qualifies, the card suggests texting the top-20 contact whose messages
fell the most from the first half of the elapsed year (1 January to the newest
message) to the second, given at least 50 earlier messages and a drop of at least
half. Otherwise there is no card.

Limits: "unanswered" only means nothing came back in that chat in time. A
goodbye that needed no reply counts; so does a message you answered by phone, in
person, in a group or in another app. A reply after 12 hours and one second does
not count. Several messages in a row are one turn, however long the wait between
them. Reading a message is not an answer. It says nothing about why.

### Other rules

A new conversation starts after at least 6 hours of silence in a 1-on-1 chat, and
whoever sends its first message started it. Messages that are not on this Mac
(not synced, or deleted) are not counted. Contacts with the same name are treated
as one person.

### Numbers shown while names are hidden

The daily average is over the days from 1 January to the newest message. People
texted are those you sent a 1-on-1 message to; the top-one and top-five shares
are of all 1-on-1 messages. An active group has at least one message in the year.

### Texting style

Shown after signature words, with or without names: average words per sent
message, the percentage of sent messages containing an emoji, and the hour of day
in which you sent the most messages (the earliest on a tie). A word is a run of
characters between spaces with a letter or digit in it. The average and the
percentage are over your sent messages that have text.

### Signature words

Signature words are your most used words, used at least 5 times, with very common
words ignored. Names are left out too, including possessives and drawn-out
spellings:

- every part of every contact's first name, last name and nickname (not the
  organization field);
- words in this year's group chat names that are not in the system word list
  (`/usr/share/dict/words`), so ordinary words such as "school" still count. If
  that list cannot be read, group names are not used, and the program says so.

### Who is counted

Each 1-on-1 handle is classified as one of:

- **automated**: a 3-6 digit short code, an alphanumeric sender ID or
  `urn:biz:` handle (these even if saved in Contacts); or an unsaved handle that
  is a no-reply/alerts/notifications email, or that you never sent a message to
  during the year. Left out of the stats unless `--include-automated` is given.
- **contact**: saved in Contacts and not automated.
- **unsaved**: anyone else you have written to; shown as their number or email.

Group chats are never classified or left out.

## Tests

    python3 -m unittest discover -v

Tests use synthetic data only. The story's browser tests (`tests/test_story.py`,
`test_sound.py`, `test_reveal.py`, `test_share.py` and `test_hide.py`) run it in
headless Google Chrome, and are skipped if Chrome is not installed. Set
`IMW_CHROME` to use another Chromium binary.

To test the app:

    bash macapp/build.sh --debug    # build/debug/iMessage Wrapped.app
    python3 macapp/smoke_test.py    # synthetic data only; windows appear briefly

To make the downloadable release:

    bash macapp/release.sh          # dist/iMessage-Wrapped.zip and .sha256

It builds a universal app where the toolchain can, signs it ad hoc without
looking in the keychain, checks that no path or name from the building Mac is in
it, and checks that the zip extracts and verifies. The bundle identifier,
`com.inbagururaj.imessagewrapped`, names the author on purpose.

A debug build accepts `--db PATH --contacts DIR` and refuses to start without
them, so it never reads your data. A release build refuses those arguments.

## How it was built

Built by Inba Gururaj with AI assistance (Claude Code).

## License

[MIT](LICENSE). iMessage and macOS are trademarks of Apple Inc. This project is
not affiliated with or endorsed by Apple.
