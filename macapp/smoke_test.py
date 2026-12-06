#!/usr/bin/env python3
"""Smoke test the debug app with synthetic data.

    bash macapp/build.sh --debug && python3 macapp/smoke_test.py [PICTURES_DIR]

Every launch is time-limited, and runs inside a sandbox that denies reading the
real Messages and AddressBook folders, so a bug could not reach them. The app's
window appears briefly several times. The release build is never launched.
"""
import glob
import json
import os
import pwd
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tests import fixtures  # noqa: E402
from tests.fixtures import apple_date, build_address_book  # noqa: E402

APP = os.path.join(ROOT, "build", "debug", "iMessage Wrapped.app")
BINARY = os.path.join(APP, "Contents", "MacOS", "iMessageWrapped")
LAUNCH_LIMIT = 45  # seconds
COMPILE_LIMIT = 100
RUN_PREFIX = "com.inbagururaj.imessagewrapped.run."
NAME = "Zeldasynthetic"
BODY = "pineapplesentinel"

failures = []


def check(ok, label):
    print("  %s %s" % ("ok  " if ok else "FAIL", label))
    if not ok:
        failures.append(label)


def sandbox_profile():
    """Deny the real data. Only the paths are named here; nothing is read."""
    library = os.path.join(pwd.getpwuid(os.getuid()).pw_dir, "Library")
    denied = " ".join('(subpath "%s")' % os.path.join(library, part) for part in
                      ("Messages", "Application Support/AddressBook"))
    return "(version 1)(allow default)(deny file-read* file-write* %s)" % denied


def synthetic_data(directory):
    database = os.path.join(directory, "synthetic.db")
    book = os.path.join(directory, "AddressBook")
    year = time.localtime().tm_year
    fixtures.build_db(database, [
        dict(date=apple_date(year, 1, 1 + i % 20, 12, i % 60),
             is_from_me=i % 2, text=BODY + " volcano 😂")
        for i in range(60)])
    build_address_book(book, [dict(first=NAME, phones=["+15555550100"])])
    return database, book


def bundle_state():
    return sorted(
        (os.path.relpath(os.path.join(folder, name), APP),
         os.stat(os.path.join(folder, name)).st_size,
         os.stat(os.path.join(folder, name)).st_mtime_ns)
        for folder, _, names in os.walk(APP) for name in names)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def launch(work, label, arguments, on_marker=None, flag=None):
    """Run the app once. on_marker(directory, process) is polled while it runs."""
    print(label)
    directory = os.path.join(work, label.replace(" ", "-"))
    os.makedirs(directory)
    if flag:  # tells the app's smoke test how this launch should end
        open(os.path.join(directory, flag), "w").close()
    log = os.path.join(directory, "app.log")
    started = time.time()
    with open(log, "wb") as output:
        process = subprocess.Popen(
            ["/usr/bin/sandbox-exec", "-p", sandbox_profile(), BINARY]
            + arguments + ["--smoke-test", directory],
            stdin=subprocess.DEVNULL, stdout=output, stderr=output,
            start_new_session=True)
        try:
            while process.poll() is None:
                if time.time() - started > LAUNCH_LIMIT:
                    check(False, "%s: finished within %d s" % (label, LAUNCH_LIMIT))
                    break
                if on_marker:
                    on_marker(directory, process)
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
    report = read_json(os.path.join(directory, "report.json"))
    check(process.returncode == 0,
          "%s: exit status %s" % (label, process.returncode))
    check(bool(report) and not report.get("watchdog"), "%s: reported" % label)
    run = report.get("runDirectory")
    if run:
        check(not os.path.exists(run), "run directory deleted on quit")
        check(report.get("runDirectoryMode") == 0o700, "run directory is private")
    with open(log, "rb") as handle:
        logged = handle.read().decode("utf-8", "replace")
    check(NAME not in logged and BODY not in logged, "nothing private logged")
    return report, directory


def logic_checks(work):
    print("logic")
    binary = os.path.join(work, "logic-check")
    sources = os.path.join(ROOT, "macapp", "Sources")
    subprocess.run(
        ["xcrun", "--sdk", "macosx", "swiftc", "-swift-version", "5",
         "-parse-as-library", "-D", "DEBUG", "-o", binary,
         os.path.join(sources, "LaunchOptions.swift"),
         os.path.join(sources, "Backend.swift"),
         os.path.join(sources, "ExportRequest.swift"),
         os.path.join(ROOT, "macapp", "Checks", "LogicCheck.swift")],
        check=True, timeout=COMPILE_LIMIT)
    result = subprocess.run([binary], capture_output=True, text=True, timeout=30)
    print(result.stdout.rstrip())
    check(result.returncode == 0,
          "launch arguments, exit codes and picture requests")


def main():
    if not os.path.exists(BINARY):
        sys.exit("Build first: bash macapp/build.sh --debug")
    pictures = sys.argv[1] if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory(prefix="imw-smoke-") as work:
        work = os.path.realpath(work)
        logic_checks(work)
        database, book = synthetic_data(work)
        inputs = ["--db", database, "--contacts", book]
        before = bundle_state()
        shots = {}

        report, directory = launch(work, "story", inputs)
        for name in ("story.png", "copied.png"):
            shots[name] = os.path.join(directory, name)
        check(report.get("phase") == "story" and report.get("loaded") is True,
              "story shown")
        check(report.get("cards", 0) > 3, "cards: %s" % report.get("cards"))
        width = report.get("webViewWidth")
        height = report.get("webViewHeight")
        check(report.get("aspectLocked") is True and width and height
              and abs(width / height - 9 / 16) < 0.01,
              "story area is 9:16 (%s x %s)" % (width, height))
        check(report.get("focused") is True, "web view has the keyboard")
        check(report.get("mutedBeforeM") is False
              and report.get("mutedAfterM") is True,
              "M mutes at once (%s, then %s)"
              % (report.get("mutedBeforeM"), report.get("mutedAfterM")))
        check(report.get("cardAfterStart") == "card-intro",
              "first key starts the story on the intro")
        check(report.get("audioState") == "running"
              and report.get("audioElapsed", 0) > 0.2
              and report.get("audioMuted") is True
              and report.get("audioFailure") == "",
              "audio runs, muted (%s, elapsed %s s %s)"
              % (report.get("audioState"), report.get("audioElapsed"),
                 report.get("audioFailure")))
        first = report.get("cardAtStart")
        check(first == "card-intro"
              and report.get("cardAfterRight") == "card-total"
              and report.get("cardAfterLeft") == first,
              "arrow keys work without a click: %s, %s, %s"
              % (first, report.get("cardAfterRight"), report.get("cardAfterLeft")))
        check(report.get("shareActions") == "copy,save,share",
              "the app offers copy, save and share (%s)" % report.get("shareActions"))
        check(report.get("badPictures") == [], "handler refuses bad requests (%s)"
              % report.get("badPictures"))
        check(report.get("refusedLeftPasteboard") is True,
              "a refused request touches nothing")
        check(report.get("copyPaused") is True
              and report.get("copyStatus") == "Copied."
              and report.get("copiedSize") == "1080x1920"
              and report.get("copyKeptCard") is True,
              "Copy image reaches a private pasteboard (%s, %s)"
              % (report.get("copyStatus"), report.get("copiedSize")))
        check(report.get("persistentStore") is False, "non-persistent store")
        check(report.get("refusedNavigations", 0) >= 2
              and report.get("stillOnStory") is True
              and report.get("windowOpenBlocked") is True
              and report.get("cardsAfterNavigation") == report.get("cards"),
              "external navigation blocked (%s refused)"
              % report.get("refusedNavigations"))
        check(report.get("commandR") is True
              and report.get("phaseAfterRegenerate") == "story"
              and report.get("reloaded") is True, "Cmd+R regenerates")
        check(report.get("focusedAfterRegenerate") is True
              and report.get("cardAfterRegenerateRight") == "card-total",
              "arrow keys work after regenerating (focus %s, %s)"
              % (report.get("focusedAfterRegenerate"),
                 report.get("cardAfterRegenerateRight")))
        check(report.get("mutedAfterRegenerateM") is True,
              "M mutes at once after regenerating")
        check(report.get("storyFiles") == ["story-2.html"], "old story removed")
        print("  slowest key response: %s s, app active: %s"
              % (report.get("slowestKeySeconds"), report.get("appActive")))

        # A directory left by a crashed run, whose process is gone.
        parent = os.path.dirname(report.get("runDirectory") or "")
        stale = None
        if parent:
            gone = subprocess.Popen(["/usr/bin/true"])
            gone.wait()
            stale = os.path.join(parent, "%s%d.stale" % (RUN_PREFIX, gone.pid))
            os.mkdir(stale, 0o700)

        def terminate(directory, process):
            if os.path.exists(os.path.join(directory, "ready")):
                os.remove(os.path.join(directory, "ready"))
                os.kill(process.pid, signal.SIGTERM)

        report, _ = launch(work, "signal", inputs, terminate, flag="hold")
        check(report.get("phase") == "story", "quit by SIGTERM after the story")
        check(stale is not None and not os.path.exists(stale),
              "stale run directory removed at launch")

        # A backend that never finishes, and leaves a file where the real one
        # keeps its temporary database copies.
        slow = os.path.join(work, "slow-python")
        child = os.path.join(work, "slow-python.pid")
        with open(slow, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\necho $$ > "%s"\necho copy > "$TMPDIR/copy.db"\n'
                         'exec /bin/sleep 30\n' % child)
        os.chmod(slow, 0o700)
        report, directory = launch(
            work, "quit while loading", inputs + ["--python", slow], terminate,
            flag="hold-loading")
        shots["loading.png"] = os.path.join(directory, "window.png")
        check(report.get("phase") == "loading", "loading screen")
        try:
            with open(child, encoding="utf-8") as handle:
                os.kill(int(handle.read()), 0)
            check(False, "backend process stopped on quit")
        except ProcessLookupError:
            check(True, "backend process stopped on quit")
        except (OSError, ValueError):
            check(False, "backend process was started")

        locked = os.path.join(work, "locked.db")
        shutil.copyfile(database, locked)
        os.chmod(locked, 0)

        def grant(directory, process):
            retry = os.path.join(directory, "retry")
            if (os.path.exists(os.path.join(directory, "needs-access"))
                    and not os.path.exists(retry)):
                os.chmod(locked, 0o600)
                open(retry, "w").close()

        report, directory = launch(
            work, "no access", ["--db", locked, "--contacts", book], grant)
        shots["needs-access.png"] = os.path.join(directory, "window.png")
        check(report.get("phase") == "needsAccess", "Full Disk Access screen")
        check(report.get("afterRetry") == "story", "Try Again then works")

        garbage = os.path.join(work, "garbage.db")
        with open(garbage, "wb") as handle:
            handle.write(b"not a database" * 100)
        for label, arguments, phase in (
                ("not set up", ["--db", os.path.join(work, "none.db"),
                                "--contacts", book], "notSetUp"),
                ("failure", ["--db", garbage, "--contacts", book], "failed"),
                ("missing python", inputs + [
                    "--python", os.path.join(work, "no-python3")],
                 "missingTools")):
            report, directory = launch(
                work, label, arguments,
                flag="close-window" if label == "not set up" else None)
            shots[phase + ".png"] = os.path.join(directory, "window.png")
            check(report.get("phase") == phase,
                  "%s screen (%s)" % (phase, report.get("phase")))

        check(bundle_state() == before, "nothing written inside the app bundle")
        check(not glob.glob(os.path.join(APP, "**", "__pycache__"),
                            recursive=True), "no __pycache__ in the bundle")
        check(subprocess.run(["codesign", "--verify", "--strict", APP],
                             timeout=30).returncode == 0, "signature still valid")
        if pictures:
            os.makedirs(pictures, exist_ok=True)
            for name, path in shots.items():
                if os.path.exists(path):
                    shutil.copyfile(path, os.path.join(pictures, name))
    print("\n%s" % ("SMOKE TEST PASSED" if not failures else
                    "SMOKE TEST FAILED: %d" % len(failures)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
