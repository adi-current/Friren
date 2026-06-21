"""
core/logger.py — Centralised logging for Friren.

Every module imports get_logger() and uses it instead of print().
This gives us:
  - Timestamped, levelled log lines
  - Rotating log file (friren.log, max 2 MB, 3 backups)
  - Console output with coloured level names (Windows-safe)
  - One call site to change verbosity for the whole application

Usage
-----
    from core.logger import get_logger
    log = get_logger(__name__)
    log.info("Model loaded in %.2fs", elapsed)
    log.warning("Voice profile not found — verification disabled")
    log.error("Ollama call failed: %s", exc)
"""

from __future__ import annotations

import logging
import logging.handlers
import os
import sys

from core.config import cfg

# ---------------------------------------------------------------------------
# Colour map for console output (ANSI, works on modern Windows terminals)
# ---------------------------------------------------------------------------
_COLOURS = {
    "DEBUG":    "\033[36m",   # cyan
    "INFO":     "\033[32m",   # green
    "WARNING":  "\033[33m",   # yellow
    "ERROR":    "\033[31m",   # red
    "CRITICAL": "\033[35m",   # magenta
}
_RESET = "\033[0m"


class _ColouredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        colour = _COLOURS.get(record.levelname, "")
        record.levelname = f"{colour}{record.levelname:<8}{_RESET}"
        return super().format(record)


# ---------------------------------------------------------------------------
# Module-level setup — called once on first import
# ---------------------------------------------------------------------------
def _setup_root_logger() -> None:
    root = logging.getLogger("friren")
    if root.handlers:
        return  # already configured

    root.setLevel(logging.DEBUG)

    # ── console handler ──────────────────────────────────────────────────────
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.DEBUG)
    ch.setFormatter(
        _ColouredFormatter(
            fmt="%(asctime)s %(levelname)s [%(name)s] %(message)s",
            datefmt="%H:%M:%S",
        )
    )
    root.addHandler(ch)

    # ── rotating file handler ────────────────────────────────────────────────
    log_path = getattr(cfg, "log_path", "friren.log")
    try:
        os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
    except Exception:
        pass

    try:
        fh = logging.handlers.RotatingFileHandler(
            log_path,
            maxBytes=2 * 1024 * 1024,  # 2 MB
            backupCount=3,
            encoding="utf-8",
        )
        fh.setLevel(logging.DEBUG)
        fh.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        root.addHandler(fh)
    except Exception as exc:
        root.warning("Could not open log file %s: %s", log_path, exc)


_setup_root_logger()


def get_logger(name: str) -> logging.Logger:
    """
    Return a child logger under the 'friren' namespace.

    Pass __name__ from the calling module:
        log = get_logger(__name__)
    """
    # Strip leading package prefixes so names stay short in output
    short = name.replace("friren.", "").replace("__main__", "main")
    return logging.getLogger(f"friren.{short}")
