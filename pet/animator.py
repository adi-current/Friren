"""
pet/animator.py — Sprite loading and frame-cycling, decoupled from QWidget.

Owns the sprite dictionary and the "which frame is showing" logic.
The widget calls next_frame(state) every animation tick and gets back
a QPixmap to display; Animator doesn't know about QLabel or QTimer.

Sprite file naming convention (in assets/sprites/):
    Friren_<state>_<n>.png      where n = 1, 2, 3...

States with only one frame (e.g. a single-pose state) just need one file;
Animator will hold it steady without erroring.

Usage
-----
    from pet.animator import Animator
    anim = Animator(sprites_dir="assets/sprites")
    pixmap = anim.next_frame("idle")   # advances + returns current frame
    anim.reset_frame("idle")           # call on state entry to start at frame 0
"""

from __future__ import annotations

import os
import re
from collections import defaultdict

from PyQt5.QtGui import QPixmap

from core.logger import get_logger

log = get_logger(__name__)

# Maps friendly state name -> list of frame indices already cycled is
# tracked internally; this dict only holds the loaded pixmaps.
_FRAME_PATTERN = re.compile(r"^Friren_([a-zA-Z]+)_(\d+)\.png$")


class Animator:
    """
    Loads all Friren_<state>_<n>.png sprites from a directory and
    serves frame-cycling per state.
    """

    def __init__(self, sprites_dir: str) -> None:
        self._sprites_dir = sprites_dir
        self._frames: dict[str, list[QPixmap]] = defaultdict(list)
        self._frame_index: dict[str, int] = defaultdict(int)
        self._load_all()

    # ------------------------------------------------------------------

    def _load_all(self) -> None:
        if not os.path.isdir(self._sprites_dir):
            log.error("Sprites directory not found: %s", self._sprites_dir)
            return

        # Collect (state -> {n: path}) so frames sort numerically, not lexically
        found: dict[str, dict[int, str]] = defaultdict(dict)

        for fname in os.listdir(self._sprites_dir):
            match = _FRAME_PATTERN.match(fname)
            if not match:
                continue
            state, n = match.group(1), int(match.group(2))
            found[state][n] = os.path.join(self._sprites_dir, fname)

        for state, frame_map in found.items():
            for n in sorted(frame_map.keys()):
                path = frame_map[n]
                pixmap = QPixmap(path)
                if pixmap.isNull():
                    log.warning("Failed to load sprite: %s", path)
                    continue
                self._frames[state].append(pixmap)

        for state, frames in self._frames.items():
            log.info("Loaded %d frame(s) for state '%s'", len(frames), state)

        if not self._frames:
            log.error(
                "No sprites loaded from %s — check Friren_<state>_<n>.png naming",
                self._sprites_dir,
            )

    # ------------------------------------------------------------------

    def has_state(self, state: str) -> bool:
        return state in self._frames and len(self._frames[state]) > 0

    def frame_count(self, state: str) -> int:
        return len(self._frames.get(state, []))

    def reset_frame(self, state: str) -> None:
        """Call when entering a state so animation starts at frame 0."""
        self._frame_index[state] = 0

    def current_frame(self, state: str) -> QPixmap | None:
        """Return the current frame without advancing."""
        frames = self._frames.get(state)
        if not frames:
            return self._fallback_pixmap()
        idx = self._frame_index[state] % len(frames)
        return frames[idx]

    def next_frame(self, state: str) -> QPixmap | None:
        """Advance to the next frame (looping) and return it."""
        frames = self._frames.get(state)
        if not frames:
            log.warning("No frames for state '%s' — using fallback", state)
            return self._fallback_pixmap()
        self._frame_index[state] = (self._frame_index[state] + 1) % len(frames)
        return frames[self._frame_index[state]]

    # ------------------------------------------------------------------

    def _fallback_pixmap(self) -> QPixmap | None:
        """
        If a state has no sprites at all, fall back to the idle frame
        so the widget never shows a blank/null pixmap.
        """
        idle_frames = self._frames.get("idle")
        if idle_frames:
            return idle_frames[0]
        return None

    # ------------------------------------------------------------------

    def reference_size(self) -> tuple[int, int]:
        """
        Size to use for the widget's fixed window size — taken from the
        idle state's first frame, falling back to any loaded frame.
        """
        idle_frames = self._frames.get("idle")
        if idle_frames:
            px = idle_frames[0]
            return max(px.width(), 64), max(px.height(), 64)
        for frames in self._frames.values():
            if frames:
                px = frames[0]
                return max(px.width(), 64), max(px.height(), 64)
        return 64, 64
