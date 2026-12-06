# iMessage Wrapped 1.0.0

The first downloadable release: a year-in-review of your iMessage history, made
entirely on your own Mac. It makes no network requests.

- An animated story with your totals, top chats, emojis, words and awards, with
  an original soundtrack.
- Copy, save or share any card as a picture. "Hide names" removes names from what
  is shown and exported.
- A universal app for Apple silicon and Intel, macOS 13 or later.

## Files

- `iMessage-Wrapped.zip`: the app.
- `iMessage-Wrapped.zip.sha256`: its checksum. With both files in one folder,
  `shasum -a 256 -c iMessage-Wrapped.zip.sha256` in Terminal checks that the
  download arrived intact.

## Install

1. Unzip the download.
2. Drag **iMessage Wrapped** into **Applications**.
3. Open it. When macOS warns that it cannot verify the app, click **Done** (or
   **Cancel**).
4. In **System Settings > Privacy & Security**, click **Open Anyway** and confirm.
5. If asked, install Apple's free Command Line Tools by following the app's steps.
6. Switch on iMessage Wrapped under **Privacy & Security > Full Disk Access**.
7. Switch it off again when you are done.

Fuller steps are in the
[README](https://github.com/inbagururaj/imsg-wrapped#download).

## Not notarized

This app is **not notarized by Apple**, because that needs a paid Apple developer
account. Apple has not checked it, and macOS cannot tell who made it, which is
why it warns you. It is signed only ad hoc. The
[source code](https://github.com/inbagururaj/imsg-wrapped) is public, and you can
build the app yourself instead.

## Tested and not tested

Tested on one Apple silicon Mac with macOS 26.6: the automated tests and a debug
build of the app, both on invented data, and that the release zip unzips and
passes `codesign --verify`.

**Not tested:** opening the downloaded release app itself, including the macOS
warning, Open Anyway and Full Disk Access steps; Intel Macs; macOS 13, 14 or 15;
and installing the Command Line Tools on a Mac that lacks them.

## Know before you use it

- Share pictures of cards, never the story's HTML file: it contains names.
- After installing a newer version, you may need to remove the app from Full Disk
  Access and add it again.
