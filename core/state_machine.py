"""
core/state_machine.py — Pure-Python state machine for Friren.

No Qt dependency.  The Qt widget observes this object via signals;
the state machine itself is a plain Python class testable in isolation.

State priority layers
---------------------
Two independent layers prevent sensor-driven states from interrupting
an active voice interaction:

  VOICE LAYER  (higher priority)
    idle  →  listening  →  thinking  →  speaking  →  idle

  PET LAYER  (lower priority, suppressed while voice is active)
    idle / walk / yawning / sleeping / annoyed / poked

The widget always displays the VOICE state when it is anything other
than "idle"; otherwise it displays the PET state.

Adding a new state
------------------
1. Add the constant below.
2. Add it to VALID_STATES.
3. Add entry/exit behaviour to on_enter() / on_exit() if needed.
4. Add a transition rule to PET_TRANSITIONS if it's a pet state.
   Voice states are managed explicitly by VoiceWorker signals.
"""

from __future__ import annotations

import collections
import time
from typing import Callable

from core.logger import get_logger

log = get_logger(__name__)

# ===========================================================================
# State constants
# ===========================================================================

# ── Voice layer ─────────────────────────────────────────────────────────────
VOICE_IDLE      = "idle"        # also the pet-layer idle state
VOICE_LISTENING = "listening"
VOICE_THINKING  = "thinking"
VOICE_SPEAKING  = "speaking"

# ── Pet layer ────────────────────────────────────────────────────────────────
PET_WALK     = "walk"
PET_SLEEPING = "sleeping"
PET_YAWNING  = "yawning"
PET_ANNOYED  = "annoyed"
PET_POKED    = "poked"
PET_SITTING  = "sitting"    # bonus state — used as alt idle / rest pose
PET_CHEERING = "cheering"   # bonus state — used as a positive reaction (e.g. command success)

VALID_STATES: frozenset[str] = frozenset({
    VOICE_IDLE, VOICE_LISTENING, VOICE_THINKING, VOICE_SPEAKING,
    PET_WALK, PET_SLEEPING, PET_YAWNING, PET_ANNOYED, PET_POKED,
    PET_SITTING, PET_CHEERING,
})

VOICE_STATES: frozenset[str] = frozenset({
    VOICE_LISTENING, VOICE_THINKING, VOICE_SPEAKING,
})

# Priority: higher number wins when multiple transitions are possible.
# Voice states always beat pet states — they're enforced externally,
# but this table is used when the widget resolves the display state.
STATE_PRIORITY: dict[str, int] = {
    VOICE_LISTENING: 100,
    VOICE_THINKING:  100,
    VOICE_SPEAKING:  100,
    PET_CHEERING:     12,
    PET_POKED:        10,
    PET_ANNOYED:       8,
    PET_SLEEPING:      5,
    PET_YAWNING:       3,
    PET_SITTING:       2,
    PET_WALK:          2,
    VOICE_IDLE:        1,
}

# ---------------------------------------------------------------------------
# Transition table for the PET layer.
# Format: state → [(candidate_state, priority), ...]
# Evaluated highest-priority-first; first condition that is True wins.
# ---------------------------------------------------------------------------
PET_TRANSITIONS: dict[str, list[tuple[str, int]]] = {
    VOICE_IDLE:  [(PET_SLEEPING, 3), (PET_ANNOYED, 2), (PET_YAWNING, 1)],
    PET_WALK:    [(PET_SLEEPING, 3), (PET_ANNOYED, 2)],
    PET_YAWNING: [(PET_SLEEPING, 3), (PET_ANNOYED, 2)],
    PET_ANNOYED:  [],   # self-managed exit
    PET_SLEEPING: [],   # self-managed exit
    PET_POKED:    [],   # timer-managed exit (widget side)
}


# ===========================================================================
# Window-switch tracker (ported from Friren.py, now testable standalone)
# ===========================================================================

class WindowSwitchTracker:
    """Rolling count of window switches within a time window."""

    def __init__(self) -> None:
        self._timestamps: collections.deque[float] = collections.deque()
        self._last_window: str = ""

    def update(self, current_window: str) -> None:
        if current_window != self._last_window:
            self._timestamps.append(time.monotonic())
            self._last_window = current_window

    def count_recent(self, window_s: float) -> int:
        cutoff = time.monotonic() - window_s
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()
        return len(self._timestamps)

    def reset(self) -> None:
        self._timestamps.clear()
        self._last_window = ""


# ===========================================================================
# StateMachine
# ===========================================================================

class StateMachine:
    """
    Pure-Python state machine.

    The Qt widget calls evaluate_pet_tick() every sensor poll interval,
    passing in the latest sensor snapshot dict.
    Voice transitions are applied directly via set_voice_state().

    Observers (the Qt widget) register via add_observer(); they receive
    (old_state, new_state) on every transition.
    """

    def __init__(self, cfg) -> None:
        self._cfg = cfg
        self._pet_state: str   = VOICE_IDLE
        self._voice_state: str = VOICE_IDLE
        self._voice_active: bool = False
        self._yawn_start: float  = 0.0
        self._observers: list[Callable[[str, str], None]] = []
        self.switch_tracker = WindowSwitchTracker()

    # ------------------------------------------------------------------
    # Observer registration
    # ------------------------------------------------------------------

    def add_observer(self, fn: Callable[[str, str], None]) -> None:
        """Register a callback called with (old_state, new_state)."""
        self._observers.append(fn)

    def _notify(self, old: str, new: str) -> None:
        for fn in self._observers:
            try:
                fn(old, new)
            except Exception as exc:
                log.error("State observer raised: %s", exc)

    # ------------------------------------------------------------------
    # Public state accessors
    # ------------------------------------------------------------------

    @property
    def display_state(self) -> str:
        """The state the widget should currently show."""
        if self._voice_active:
            return self._voice_state
        return self._pet_state

    @property
    def pet_state(self) -> str:
        return self._pet_state

    @property
    def voice_state(self) -> str:
        return self._voice_state

    @property
    def voice_active(self) -> bool:
        return self._voice_active

    # ------------------------------------------------------------------
    # Voice-layer transitions (called by VoiceWorker signals)
    # ------------------------------------------------------------------

    def set_voice_state(self, state: str) -> None:
        """
        Drive the voice layer.  Called from the Qt widget's slots,
        which receive signals from VoiceWorker.

        Passing VOICE_IDLE ends the voice interaction and returns
        control to the pet layer.
        """
        if state not in VALID_STATES:
            log.warning("set_voice_state: unknown state %r — ignored", state)
            return

        old = self.display_state

        if state == VOICE_IDLE:
            self._voice_active = False
            self._voice_state  = VOICE_IDLE
        else:
            self._voice_active = True
            self._voice_state  = state

        new = self.display_state
        if new != old:
            log.debug("voice transition: %s → %s", old, new)
            self._notify(old, new)

    # ------------------------------------------------------------------
    # Pet-layer transitions (called by sensor tick)
    # ------------------------------------------------------------------

    def evaluate_pet_tick(self, snapshot: dict) -> None:
        """
        Called every SENSOR_POLL_MS by the widget's behavior timer.
        Evaluates sensor data and fires pet-layer transitions.
        Does nothing if the voice layer is active.
        """
        if self._voice_active:
            return   # voice layer has priority; sensor logic suspended

        self.switch_tracker.update(snapshot.get("active_window", ""))

        current = self._pet_state

        # Self-managed exit states — handled below
        if current == PET_ANNOYED:
            self._check_annoyed_exit()
            return
        if current == PET_SLEEPING:
            self._check_sleeping_exit(snapshot.get("idle_seconds", 0.0))
            return
        if current == PET_YAWNING:
            self._check_yawning_exit(snapshot)
            return
        if current == PET_POKED:
            return   # timer-managed on widget side

        # General priority-ordered evaluation
        candidates = sorted(
            PET_TRANSITIONS.get(current, []),
            key=lambda t: t[1],
            reverse=True,
        )
        for target, _ in candidates:
            if self._condition_met(target, snapshot):
                self._apply_pet_transition(target, snapshot)
                return

    def force_pet_state(self, state: str) -> None:
        """
        Directly set the pet state (e.g. from widget mouse events).
        Bypasses condition checks.
        """
        if state not in VALID_STATES:
            log.warning("force_pet_state: unknown state %r — ignored", state)
            return
        old = self.display_state
        self._pet_state = state
        new = self.display_state
        if new != old:
            log.debug("pet forced: %s → %s", old, new)
            self._notify(old, new)

    # ------------------------------------------------------------------
    # Condition evaluation
    # ------------------------------------------------------------------

    def _condition_met(self, target: str, snap: dict) -> bool:
        cfg = self._cfg
        if target == PET_SLEEPING:
            return snap.get("idle_seconds", 0.0) > cfg.idle_sleep_threshold_s
        if target == PET_ANNOYED:
            return (
                self.switch_tracker.count_recent(cfg.annoy_window_s)
                > cfg.annoy_switch_count
            )
        if target == PET_YAWNING:
            return (
                snap.get("time_of_day") == "night"
                and self._pet_state == VOICE_IDLE
            )
        return False

    # ------------------------------------------------------------------
    # Self-managed exit checks
    # ------------------------------------------------------------------

    def _check_sleeping_exit(self, idle_seconds: float) -> None:
        if idle_seconds < 5:
            self._apply_pet_transition(VOICE_IDLE, {})

    def _check_annoyed_exit(self) -> None:
        cfg = self._cfg
        if (
            self.switch_tracker.count_recent(cfg.annoy_window_s)
            <= cfg.annoy_switch_count // 2
        ):
            self._apply_pet_transition(VOICE_IDLE, {})

    def _check_yawning_exit(self, snap: dict) -> None:
        elapsed_ms = (time.monotonic() - self._yawn_start) * 1000
        if elapsed_ms < self._cfg.yawn_duration_ms:
            return
        if snap.get("idle_seconds", 0.0) > self._cfg.idle_sleep_threshold_s:
            self._apply_pet_transition(PET_SLEEPING, snap)
        else:
            self._apply_pet_transition(VOICE_IDLE, snap)

    # ------------------------------------------------------------------
    # Internal transition applier
    # ------------------------------------------------------------------

    def _apply_pet_transition(self, new_state: str, snap: dict) -> None:
        if new_state == self._pet_state:
            return

        old_display = self.display_state
        old_pet     = self._pet_state

        # Entry side effects
        if new_state == PET_YAWNING:
            self._yawn_start = time.monotonic()

        log.debug("pet transition: %s → %s", old_pet, new_state)
        self._pet_state = new_state

        new_display = self.display_state
        if new_display != old_display:
            self._notify(old_display, new_display)
