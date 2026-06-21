"""
pet/sound_engine.py — Sound playback, decoupled from QWidget.

Owns one QSoundEffect instance, reused across all states (cheaper than
creating a new player per call). Missing sound files are skipped with
a one-time log message, never an exception.

Sound file naming convention (in assets/sounds/):
    <state>.wav      e.g. sleep.wav, annoyed.wav, poked.wav

Usage
-----
    from pet.sound_engine import SoundEngine
    sfx = SoundEngine(sounds_dir="assets/sounds", parent=widget)
    sfx.play("sleeping")     # no-op if file missing or muted
    sfx.set_muted(True)
"""

from __future__ import annotations

import os

from PyQt5.QtCore import QUrl, QObject
from PyQt5.QtMultimedia import QSoundEffect

from core.logger import get_logger

log = get_logger(__name__)

# State name -> sound filename (without directory)
SOUND_MAP: dict[str, str] = {
    "sleeping": "sleep.wav",
    "annoyed":  "annoyed.wav",
    "poked":    "poke.wav",
    "yawning":  "yawn.wav",
    "listening": "listening.wav",
    "thinking":  "thinking.wav",
    "speaking":  "speaking.wav",
    "cheering":  "cheer.wav",
}


class SoundEngine:
    def __init__(self, sounds_dir: str, parent: QObject | None = None) -> None:
        self._muted = False
        self._sfx = QSoundEffect(parent)
        self._sfx.setVolume(0.8)
        self._urls: dict[str, QUrl] = self._preload(sounds_dir)

    # ------------------------------------------------------------------

    def _preload(self, sounds_dir: str) -> dict[str, QUrl]:
        urls: dict[str, QUrl] = {}
        for state, filename in SOUND_MAP.items():
            full_path = os.path.join(sounds_dir, filename)
            if os.path.isfile(full_path):
                urls[state] = QUrl.fromLocalFile(full_path)
            else:
                log.info("Sound file not found (optional): %s", full_path)
        return urls

    # ------------------------------------------------------------------

    def play(self, state: str) -> None:
        if self._muted:
            return
        url = self._urls.get(state)
        if url is None:
            return
        self._sfx.setSource(url)
        self._sfx.play()

    def set_muted(self, muted: bool) -> None:
        self._muted = muted

    @property
    def muted(self) -> bool:
        return self._muted
