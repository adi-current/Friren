"""
voice/voice_worker.py — Background-thread voice pipeline coordinator.

This is the QObject from our architecture review: it lives on a QThread,
owns Listener/Verifier/Transcriber/Thinker/Speaker, and emits Qt signals
to drive the GUI's state machine. It never touches Qt widgets directly.

Thread ownership
-----------------
VoiceWorker is constructed on the GUI thread but immediately moved to a
QThread via moveToThread(). All of its methods that do real work
(_run_turn) execute on that worker thread once the thread starts.

Trigger mechanism
------------------
GUI thread calls `worker.trigger_listen.emit()` (non-blocking) when the
user wants Friren to listen — e.g. a hotkey or a click. The worker side
uses a threading.Event so it can block-wait without polling, without
blocking the GUI thread that fired the signal.

Signals (worker → GUI)
-----------------------
state_changed(str)         — voice state transition: listening/thinking/speaking/idle
transcript_ready(str)      — what Whisper heard
command_matched(str, str)  — (command_name, reply) when the command layer fires
error_occurred(str)        — any exception, with a human-readable message
"""

from __future__ import annotations

import threading

from PyQt5.QtCore import QObject, pyqtSignal

from core.config import cfg as default_cfg
from core.logger import get_logger
from core.memory import Memory
from core.state_machine import VOICE_IDLE, VOICE_LISTENING, VOICE_THINKING, VOICE_SPEAKING
from voice.listener import Listener
from voice.verifier import Verifier
from voice.transcriber import Transcriber
from voice.thinker import Thinker
from voice.speaker import Speaker
from plugins.base import registry as command_registry

log = get_logger(__name__)


class VoiceWorker(QObject):
    # ── Outgoing signals (worker → GUI, queued automatically across threads) ──
    state_changed     = pyqtSignal(str)
    transcript_ready   = pyqtSignal(str)
    command_matched    = pyqtSignal(str, str)
    error_occurred      = pyqtSignal(str)

    def __init__(self, cfg=None) -> None:
        super().__init__()
        self._cfg = cfg or default_cfg

        self._listener    = Listener(self._cfg)
        self._verifier    = Verifier(self._cfg)
        self._transcriber = Transcriber(self._cfg)
        self._thinker      = Thinker(self._cfg)
        self._speaker      = Speaker(self._cfg)
        self._memory        = Memory(
            db_path=self._cfg.db_path,
            max_history_turns=self._cfg.history_turns,
        )

        self._trigger_event = threading.Event()
        self._running       = True

    # ------------------------------------------------------------------
    # GUI-facing trigger — connect a Qt signal to this slot, OR call
    # directly from any thread (threading.Event is thread-safe).
    # ------------------------------------------------------------------

    def trigger_listen(self) -> None:
        """Wake the worker loop to begin a listening turn."""
        self._trigger_event.set()

    def stop(self) -> None:
        """Signal the worker loop to exit cleanly."""
        self._running = False
        self._trigger_event.set()   # wake it up so it can see _running is False

    # ------------------------------------------------------------------
    # Main loop — connected to QThread.started
    # ------------------------------------------------------------------

    def run(self) -> None:
        log.info("VoiceWorker starting — preloading models…")
        try:
            self._transcriber.load()
            self._verifier.load()
            self._speaker.load()
        except Exception as exc:
            self.error_occurred.emit(f"Model preload failed: {exc}")
            log.error("Model preload failed: %s", exc)

        log.info("VoiceWorker ready — waiting for trigger_listen")

        while self._running:
            self._trigger_event.wait()
            self._trigger_event.clear()
            if not self._running:
                break
            self._run_turn()

        self._memory.close()
        log.info("VoiceWorker stopped")

    # ------------------------------------------------------------------
    # One full pipeline turn
    # ------------------------------------------------------------------

    def _run_turn(self) -> None:
        try:
            # ── 1. Listen ──────────────────────────────────────────────
            self.state_changed.emit(VOICE_LISTENING)
            audio = self._listener.record()

            if len(audio) == 0:
                log.debug("No speech detected this turn")
                self.state_changed.emit(VOICE_IDLE)
                return

            # ── 2. Verify speaker ──────────────────────────────────────
            if not self._verifier.verify(audio):
                log.info("Speaker not authorized — ignoring turn")
                self.state_changed.emit(VOICE_IDLE)
                return

            # ── 3. Transcribe ──────────────────────────────────────────
            self.state_changed.emit(VOICE_THINKING)
            transcript = self._transcriber.transcribe(audio)

            if not transcript:
                log.debug("Empty transcript — nothing to do")
                self.state_changed.emit(VOICE_IDLE)
                return

            self.transcript_ready.emit(transcript)
            self._memory.add_turn("user", transcript)

            # ── 4. Command layer (instant path) ────────────────────────
            command_reply = command_registry.handle(transcript)

            if command_reply is not None:
                self.command_matched.emit(transcript, command_reply)
                reply = command_reply
            else:
                # ── 5. LLM (conversational path) ─────────────────────────
                history = self._memory.get_history()
                reply = self._thinker.think(transcript, history=history)

            self._memory.add_turn("assistant", reply)

            # ── 6. Speak ────────────────────────────────────────────────
            self.state_changed.emit(VOICE_SPEAKING)
            self._speaker.speak(reply)

        except Exception as exc:
            log.error("Voice turn error: %s", exc)
            self.error_occurred.emit(str(exc))

        finally:
            self.state_changed.emit(VOICE_IDLE)
