"""
plugins/builtin_commands.py — Default built-in commands for Friren.

Each command is self-contained and self-registering via @command().
Add new commands here or in separate files in the plugins/ directory —
no other file needs to change.

Security note: subprocess.Popen is called with shell=False and a list
of arguments wherever possible.  User-supplied values are NEVER passed
to subprocess — only hardcoded executable names are used.
"""

from __future__ import annotations

import datetime
import subprocess

from plugins.base import command
from core.logger import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Helper — safe app launcher (shell=False, hardcoded names only)
# ---------------------------------------------------------------------------

def _launch(args: list[str]) -> None:
    """Launch a process safely. Logs errors instead of crashing."""
    try:
        subprocess.Popen(args, shell=False)
    except FileNotFoundError:
        log.error("Could not launch %s — is it installed?", args[0])
    except Exception as exc:
        log.error("Launch error for %s: %s", args[0], exc)


# ---------------------------------------------------------------------------
# App launchers
# ---------------------------------------------------------------------------

@command(
    keywords=["chrome", "browser"],
    action_words={"open", "launch", "start"},
    description="Opens Google Chrome",
)
def open_chrome() -> str:
    _launch(["chrome"])
    return "Opening Chrome for you."


@command(
    keywords=["vs code", "vscode", "visual studio code", "code editor"],
    action_words={"open", "launch", "start"},
    description="Opens VS Code",
)
def open_vscode() -> str:
    _launch(["code"])
    return "Opening VS Code."


@command(
    keywords=["file explorer", "explorer", "files", "folder"],
    action_words={"open", "launch", "show"},
    description="Opens Windows File Explorer",
)
def open_explorer() -> str:
    _launch(["explorer"])
    return "Opening File Explorer."


@command(
    keywords=["notepad"],
    action_words={"open", "launch", "start"},
    description="Opens Notepad",
)
def open_notepad() -> str:
    _launch(["notepad"])
    return "Opening Notepad."


@command(
    keywords=["calculator", "calc"],
    action_words={"open", "launch", "start"},
    description="Opens Calculator",
)
def open_calculator() -> str:
    _launch(["calc"])
    return "Opening the calculator."


@command(
    keywords=["task manager"],
    action_words={"open", "launch", "show"},
    description="Opens Task Manager",
)
def open_task_manager() -> str:
    _launch(["taskmgr"])
    return "Opening Task Manager."


# ---------------------------------------------------------------------------
# Date / time queries
# ---------------------------------------------------------------------------

@command(
    keywords=["time"],
    action_words={"what", "tell", "show", "give", "check"},
    description="Tells the current time",
)
def get_time() -> str:
    now = datetime.datetime.now().strftime("%I:%M %p")
    return f"It's {now}."


@command(
    keywords=["date", "day", "today"],
    action_words={"what", "tell", "show", "give", "check"},
    description="Tells today's date",
)
def get_date() -> str:
    today = datetime.datetime.now().strftime("%A, %B %d %Y")
    return f"Today is {today}."
