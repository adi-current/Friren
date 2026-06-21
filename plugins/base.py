"""
plugins/base.py — Plugin interface for Friren commands.

Every command is a subclass of BaseCommand.  The CommandRegistry
auto-discovers all BaseCommand subclasses registered via @command()
or found in the plugins/ directory.

Adding a new command
--------------------
Create a file in plugins/ and decorate a function:

    from plugins.base import command

    @command(
        keywords=["spotify", "music"],
        action_words={"open", "launch", "play"},
        description="Opens Spotify",
    )
    def open_spotify() -> str:
        import subprocess
        subprocess.Popen("spotify", shell=False)
        return "Opening Spotify for you."

Or subclass BaseCommand directly for more control.

The CommandRegistry is a singleton imported as:
    from plugins.base import registry
    reply = registry.handle(transcript)   # returns str | None
"""

from __future__ import annotations

import importlib
import os
import pkgutil
from abc import ABC, abstractmethod
from typing import Callable

from core.logger import get_logger

log = get_logger(__name__)


# ===========================================================================
# Base class
# ===========================================================================

class BaseCommand(ABC):
    """
    Abstract base for all Friren commands.

    Attributes
    ----------
    keywords : list[str]
        Lowercase phrases that must appear in the transcript.
    action_words : set[str]
        At least one must appear alongside a keyword for the command
        to fire.  Prevents "I use Chrome daily" from opening Chrome.
    description : str
        Human-readable description (shown in help / logs).
    """

    keywords:     list[str] = []
    action_words: set[str]  = {
        "open", "launch", "start", "run", "close",
        "show", "tell", "what", "give", "check",
    }
    description: str = ""

    @abstractmethod
    def execute(self) -> str:
        """
        Run the command.  Return a reply string Friren will speak.
        Must never block for more than ~200 ms; spawn subprocesses
        for anything longer.
        """

    def matches(self, transcript: str) -> bool:
        """
        Return True if this command should handle the transcript.
        Override for custom matching logic.
        """
        lowered = transcript.lower()
        words   = set(lowered.split())
        has_action = bool(words & self.action_words)
        if not has_action:
            return False
        return any(kw in lowered for kw in self.keywords)


# ===========================================================================
# @command decorator — wraps a plain function as a BaseCommand subclass
# ===========================================================================

def command(
    keywords:     list[str],
    action_words: set[str] | None = None,
    description:  str = "",
) -> Callable:
    """
    Decorator that turns a function into a self-registering BaseCommand.

    The decorated function must return a str (the spoken reply).

    Example
    -------
        @command(keywords=["notepad"], action_words={"open", "launch"})
        def open_notepad() -> str:
            import subprocess
            subprocess.Popen(["notepad.exe"])
            return "Opening Notepad."
    """
    def decorator(fn: Callable) -> Callable:
        # Build a concrete subclass dynamically
        cmd_cls = type(
            fn.__name__,
            (BaseCommand,),
            {
                "keywords":     [kw.lower() for kw in keywords],
                "action_words": action_words or BaseCommand.action_words,
                "description":  description or fn.__doc__ or fn.__name__,
                "execute":      lambda self: fn(),
            },
        )
        # Auto-register into the global registry
        registry._register(cmd_cls())
        log.debug("Command registered: %s (%s)", fn.__name__, keywords)
        return fn

    return decorator


# ===========================================================================
# CommandRegistry
# ===========================================================================

class CommandRegistry:
    """
    Holds all registered commands and dispatches transcripts to them.

    Commands are matched in registration order; the first match wins.
    (Register more specific commands before broader ones.)
    """

    def __init__(self) -> None:
        self._commands: list[BaseCommand] = []

    # ------------------------------------------------------------------

    def _register(self, cmd: BaseCommand) -> None:
        self._commands.append(cmd)

    def register(self, cmd: BaseCommand) -> None:
        """Manually register a BaseCommand instance."""
        self._commands.append(cmd)
        log.debug("Command registered: %s", type(cmd).__name__)

    # ------------------------------------------------------------------

    def handle(self, transcript: str) -> str | None:
        """
        Try every registered command against the transcript.
        Return the reply string of the first match, or None.
        """
        for cmd in self._commands:
            try:
                if cmd.matches(transcript):
                    log.info("Command matched: %s", type(cmd).__name__)
                    return cmd.execute()
            except Exception as exc:
                log.error("Command %s raised: %s", type(cmd).__name__, exc)
        return None

    # ------------------------------------------------------------------

    def discover(self, plugins_dir: str | None = None) -> None:
        """
        Import every module in the plugins/ directory so that
        @command-decorated functions self-register.

        Call once at startup after creating the registry singleton.
        """
        if plugins_dir is None:
            plugins_dir = os.path.dirname(__file__)

        package_name = __name__.rsplit(".", 1)[0]   # "plugins"

        for finder, module_name, _ in pkgutil.iter_modules([plugins_dir]):
            full_name = f"{package_name}.{module_name}"
            if full_name == __name__:
                continue   # skip base.py itself
            try:
                importlib.import_module(full_name)
                log.debug("Plugin loaded: %s", full_name)
            except Exception as exc:
                log.error("Failed to load plugin %s: %s", full_name, exc)

    # ------------------------------------------------------------------

    def list_commands(self) -> list[str]:
        """Return descriptions of all registered commands (for help/debug)."""
        return [
            f"{type(c).__name__}: {c.description} — keywords={c.keywords}"
            for c in self._commands
        ]


# Singleton — import from anywhere with:  from plugins.base import registry
registry = CommandRegistry()
