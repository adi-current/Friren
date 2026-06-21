"""
main.py — Friren application entry point.

Run with:
    python main.py

Requires (see requirements.txt):
    PyQt5, faster-whisper, ollama, sounddevice, numpy, piper-tts,
    resemblyzer, soundfile

Also requires:
    - Ollama running locally with the configured model pulled
      (e.g. `ollama run phi3` once, to download it)
    - voice_profile.npy in the project root (run enroll.py first)
    - Piper voice model file referenced in friren.toml / config defaults
    - assets/sprites/ populated with Friren_<state>_<n>.png files
"""

from __future__ import annotations

import sys

# ---------------------------------------------------------------------------
# CRITICAL — must stay the first real import in this file.
#
# On Windows, importing PyTorch AFTER PyQt5 has already loaded its own
# Qt DLLs causes WinError 1114 ("DLL initialization routine failed",
# specifically on torch/lib/c10.dll). This is a known PyTorch/Windows
# bug (pytorch/pytorch#166628) — the same torch install works fine
# stand-alone, but fails once PyQt5 has touched the process first.
#
# faster-whisper and resemblyzer both pull in torch as a dependency,
# and they're only imported later, inside VoiceWorker on a background
# thread — by which point PyQt5 (imported below) has already loaded.
# Importing torch explicitly here, before PyQt5, guarantees torch's
# DLLs initialize first and avoids the conflict entirely.
#
# Do not remove this or reorder it below the PyQt5 import.
# ---------------------------------------------------------------------------
try:
    import torch  # noqa: F401
except ImportError:
    pass  # torch not installed yet — let the real error surface later, in VoiceWorker

from PyQt5.QtWidgets import QApplication

from core.config import cfg
from core.logger import get_logger
from plugins.base import registry as command_registry
import plugins.builtin_commands  # noqa: F401 — self-registers via @command
from pet.friren_widget import DesktopFriren

log = get_logger(__name__)


def main() -> int:
    log.info("Starting Friren…")
    log.debug("Config: %s", cfg.dump())

    # Discover any additional plugin files in plugins/ beyond builtin_commands
    command_registry.discover()
    log.info("Registered commands: %d", len(command_registry.list_commands()))
    for desc in command_registry.list_commands():
        log.debug("  %s", desc)

    app = QApplication(sys.argv)
    widget = DesktopFriren(cfg)
    widget.show()

    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
