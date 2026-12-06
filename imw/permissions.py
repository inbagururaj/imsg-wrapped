"""Check that the Messages database can be read (macOS Full Disk Access)."""
import os
import subprocess
import sys

CHAT_DB_PATH = os.path.expanduser("~/Library/Messages/chat.db")
SETTINGS_URL = (
    "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
)


class AccessDenied(Exception):
    """macOS did not allow the database to be read."""


class NotSetUp(Exception):
    """There is no Messages database."""


def _try_read(path):
    # Actually open and read: existence or mode checks do not reveal whether
    # macOS privacy protection will allow access.
    with open(path, "rb") as handle:
        handle.read(16)


def _open_settings():
    try:
        subprocess.run(["open", SETTINGS_URL], check=False)
    except OSError:
        print("Could not open System Settings automatically.")


def probe(path):
    """Return path if it can be read. Never prompts or opens anything."""
    try:
        _try_read(path)
    except FileNotFoundError:
        raise NotSetUp()
    except PermissionError:
        raise AccessDenied()
    return path


def ensure_access(path=CHAT_DB_PATH):
    """Return `path` once it is readable; otherwise exit with an explanation."""
    if sys.platform != "darwin":
        sys.exit("imessage-wrapped only runs on macOS.")

    opened_settings = False
    while True:
        try:
            _try_read(path)
            return path
        except FileNotFoundError:
            sys.exit(
                "No Messages database found. Set up the Messages app on this "
                "Mac (sign in and let it sync), then run this again."
            )
        except PermissionError:
            pass
        except OSError as error:
            sys.exit("Could not read the Messages database: %s" % error.strerror)

        if not opened_settings:
            _open_settings()
            opened_settings = True
        print(
            "\nPermission denied reading the Messages database.\n"
            "Enable Full Disk Access for the terminal app running this script:\n"
            "  System Settings > Privacy & Security > Full Disk Access\n"
            "If it still fails after enabling it, fully quit and reopen the "
            "terminal app, then rerun."
        )
        try:
            answer = input("Press Enter to retry, or q to quit: ")
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit("Cancelled.")
        if answer.strip().lower() == "q":
            sys.exit("Quit.")
