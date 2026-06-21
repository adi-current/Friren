"""
pet/friren_widget.py — DesktopFriren QWidget (Part 6: voice integration).

This is the GUI-thread half of the architecture from our design review.
It composes, rather than reimplements:

  - core.state_machine.StateMachine   (pure logic, no Qt)
  - pet.animator.Animator             (sprite loading + frame cycling)
  - pet.sound_engine.SoundEngine      (QSoundEffect wrapper)
  - pet.sensor_worker.SensorWorker    (Win32 polling on its own thread)
  - voice.voice_worker.VoiceWorker    (voice pipeline on its own thread)

The widget itself only handles: window setup, mouse events, the context
menu, and translating StateMachine/worker signals into pixmap updates.
All business logic lives in the composed objects above.

Mouse / keyboard trigger for voice
------------------------------------
Left double-click anywhere on the sprite triggers a listening turn
(single click is reserved for the existing poke reaction, matching
Part 5 behaviour). This avoids accidental voice triggers from a
single poke-click.
"""

from __future__ import annotations

import os

from PyQt5.QtWidgets import (
    QApplication, QWidget, QLabel, QDesktopWidget, QMenu, QAction,
)
from PyQt5.QtGui import QPixmap
from PyQt5.QtCore import Qt, QTimer, QThread, QMetaObject, QEventLoop

from core.config import cfg as default_cfg
from core.logger import get_logger
from core.state_machine import (
    StateMachine,
    VOICE_IDLE, VOICE_LISTENING, VOICE_THINKING, VOICE_SPEAKING,
    PET_WALK, PET_SLEEPING, PET_YAWNING, PET_ANNOYED, PET_POKED,
    PET_SITTING, PET_CHEERING,
    VOICE_STATES,
)
from pet.animator import Animator
from pet.sound_engine import SoundEngine
from pet.sensor_worker import SensorWorker
from voice.voice_worker import VoiceWorker

log = get_logger(__name__)

# States whose animation should run at a faster tick (more "alive" feeling)
_FAST_TICK_STATES = {PET_ANNOYED, VOICE_LISTENING, VOICE_THINKING, VOICE_SPEAKING}
_SLOW_TICK_STATES = {PET_SLEEPING}


class DesktopFriren(QWidget):
    def __init__(self, cfg=None) -> None:
        super().__init__()
        self._cfg = cfg or default_cfg

        # ----- Composed subsystems -----
        self._sm       = StateMachine(self._cfg)
        self._animator = Animator(self._resolve_path(self._cfg.sprites_dir))
        self._sound    = SoundEngine(self._resolve_path(self._cfg.sounds_dir), parent=self)

        # ----- Settings flags -----
        self._paused: bool = False

        # ----- Drag tracking -----
        self._drag_offset = None
        self._double_click_timer_active = False

        # ----- Walk scheduling state (still widget-local; purely visual/timer-driven) -----
        self.walk_speed           = 4
        self.walk_direction       = 1
        self.walk_ticks_remaining = 0

        self._sm.add_observer(self._on_state_changed)

        self._init_ui()
        self._init_timers()
        self._init_sensor_thread()
        self._init_voice_thread()

    # ------------------------------------------------------------------
    # Path resolution — sprite/sound dirs are relative to this file's
    # project root, not the current working directory.
    # ------------------------------------------------------------------

    def _resolve_path(self, relative: str) -> str:
        if os.path.isabs(relative):
            return relative
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(project_root, relative)

    # ------------------------------------------------------------------
    # UI setup
    # ------------------------------------------------------------------

    def _init_ui(self) -> None:
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)

        self.label = QLabel(self)
        self.sprite_width, self.sprite_height = self._animator.reference_size()
        self.setFixedSize(self.sprite_width, self.sprite_height)
        self.label.setGeometry(0, 0, self.sprite_width, self.sprite_height)
        self.label.setScaledContents(True)

        first_frame = self._animator.current_frame(VOICE_IDLE)
        if first_frame is not None:
            self.label.setPixmap(first_frame)

        screen_geometry    = QDesktopWidget().availableGeometry()
        self.screen_width  = screen_geometry.width()
        self.screen_height = screen_geometry.height()

        margin = 20
        x = self.screen_width  - self.sprite_width  - margin
        y = self.screen_height - self.sprite_height - margin
        self.move(x, y)

    def _init_timers(self) -> None:
        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self._on_anim_tick)
        self.anim_timer.start(500)

        self.walk_timer = QTimer(self)
        self.walk_timer.setSingleShot(True)
        self.walk_timer.timeout.connect(self._start_walking)
        self._schedule_next_walk()

        self.poke_timer = QTimer(self)
        self.poke_timer.setSingleShot(True)
        self.poke_timer.timeout.connect(self._on_poke_timer)

        # Double-click detection window (distinguishes poke from voice-trigger)
        self.click_timer = QTimer(self)
        self.click_timer.setSingleShot(True)
        self.click_timer.setInterval(250)
        self.click_timer.timeout.connect(self._on_single_click_confirmed)
        self._pending_click = False

    # ------------------------------------------------------------------
    # Background thread setup — sensors
    # ------------------------------------------------------------------

    def _init_sensor_thread(self) -> None:
        self.sensor_thread = QThread(self)
        self.sensor_worker = SensorWorker(poll_ms=self._cfg.sensor_poll_ms)
        self.sensor_worker.moveToThread(self.sensor_thread)
        self.sensor_worker.snapshot_ready.connect(self._on_sensor_snapshot)
        self.sensor_thread.started.connect(self.sensor_worker.run)
        self.sensor_thread.start()

    # ------------------------------------------------------------------
    # Background thread setup — voice pipeline
    # ------------------------------------------------------------------

    def _init_voice_thread(self) -> None:
        self.voice_thread = QThread(self)
        self.voice_worker = VoiceWorker(self._cfg)
        self.voice_worker.moveToThread(self.voice_thread)

        self.voice_worker.state_changed.connect(self._on_voice_state)
        self.voice_worker.transcript_ready.connect(self._on_transcript)
        self.voice_worker.command_matched.connect(self._on_command)
        self.voice_worker.error_occurred.connect(self._on_voice_error)

        self.voice_thread.started.connect(self.voice_worker.run)
        self.voice_thread.start()

    # ------------------------------------------------------------------
    # Slots — voice worker signals (GUI thread, queued-connection safe)
    # ------------------------------------------------------------------

    def _on_voice_state(self, state: str) -> None:
        """Drives the voice layer of the state machine."""
        self._sm.set_voice_state(state)

    def _on_transcript(self, text: str) -> None:
        log.info("Heard: %s", text)
        self.setToolTip(text)

    def _on_command(self, transcript: str, reply: str) -> None:
        log.info("Command matched for %r → %r", transcript, reply)
        # Optional: trigger a cheering reaction on successful command
        # (kept subtle — only if not already mid-voice-interaction display)

    def _on_voice_error(self, message: str) -> None:
        log.error("Voice pipeline error: %s", message)
        # State machine already returns to idle in VoiceWorker's finally block

    # ------------------------------------------------------------------
    # Slot — sensor worker signal
    # ------------------------------------------------------------------

    def _on_sensor_snapshot(self, snapshot: dict) -> None:
        if self._paused:
            return
        self._sm.evaluate_pet_tick(snapshot)

    # ------------------------------------------------------------------
    # State machine observer — translates transitions into sprite/sound
    # ------------------------------------------------------------------

    def _on_state_changed(self, old_state: str, new_state: str) -> None:
        log.debug("Display state: %s → %s", old_state, new_state)

        self._animator.reset_frame(new_state)
        frame = self._animator.current_frame(new_state)
        if frame is not None:
            self.label.setPixmap(frame)

        self._sound.play(new_state)

        # Adjust animation tick speed per state for a livelier feel
        if new_state in _FAST_TICK_STATES:
            self.anim_timer.setInterval(180)
        elif new_state in _SLOW_TICK_STATES:
            self.anim_timer.setInterval(2000)
        else:
            self.anim_timer.setInterval(500)

        if new_state == PET_YAWNING:
            pass  # yawn duration handled inside StateMachine via monotonic clock

        if new_state == PET_POKED:
            self.poke_timer.start(self._cfg.poked_duration_ms)

    # ------------------------------------------------------------------
    # Animation tick
    # ------------------------------------------------------------------

    def _on_anim_tick(self) -> None:
        if self._paused:
            return

        state = self._sm.display_state

        if state in VOICE_STATES or state in (
            PET_SLEEPING, PET_YAWNING, PET_ANNOYED, PET_POKED,
            PET_SITTING, PET_CHEERING,
        ):
            frame = self._animator.next_frame(state)
            if frame is not None:
                self.label.setPixmap(frame)
            return

        # Walk layer composites over idle
        if self._sm.pet_state == PET_WALK:
            frame = self._animator.next_frame(PET_WALK)
            if frame is not None:
                self.label.setPixmap(frame)
            self._do_walk_step()
        else:
            frame = self._animator.next_frame(VOICE_IDLE)
            if frame is not None:
                self.label.setPixmap(frame)

    # ------------------------------------------------------------------
    # Poke timer exit
    # ------------------------------------------------------------------

    def _on_poke_timer(self) -> None:
        if self._sm.pet_state == PET_POKED:
            self._sm.force_pet_state(VOICE_IDLE)

    # ------------------------------------------------------------------
    # Walk layer
    # ------------------------------------------------------------------

    def _do_walk_step(self) -> None:
        new_x = self.x() + (self.walk_speed * self.walk_direction)
        max_x = self.screen_width - self.sprite_width
        if new_x < 0:
            new_x = 0
            self.walk_direction = 1
        elif new_x > max_x:
            new_x = max_x
            self.walk_direction = -1
        self.move(new_x, self.y())
        self.walk_ticks_remaining -= 1
        if self.walk_ticks_remaining <= 0:
            self._stop_walking()

    def _start_walking(self) -> None:
        import random
        if self._sm.pet_state in (PET_SLEEPING, PET_ANNOYED) or self._sm.voice_active:
            self._schedule_next_walk()
            return
        self.walk_direction       = random.choice([-1, 1])
        walk_distance             = random.randint(50, 150)
        self.walk_ticks_remaining = walk_distance // self.walk_speed
        self._sm.force_pet_state(PET_WALK)
        self.anim_timer.setInterval(200)

    def _stop_walking(self) -> None:
        if self._sm.pet_state == PET_WALK:
            self._sm.force_pet_state(VOICE_IDLE)
        self._schedule_next_walk()

    def _schedule_next_walk(self) -> None:
        import random
        delay_ms = random.randint(5000, 15000)
        self.walk_timer.start(delay_ms)

    # ------------------------------------------------------------------
    # Mouse interactions
    # ------------------------------------------------------------------

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()

            if self._pending_click:
                # Second click within the window → double-click → trigger voice
                self._pending_click = False
                self.click_timer.stop()
                self._trigger_voice_listen()
            else:
                self._pending_click = True
                self.click_timer.start()

    def _on_single_click_confirmed(self) -> None:
        """Fires if no second click arrived within the double-click window."""
        self._pending_click = False
        if not self._paused and not self._sm.voice_active:
            self._sm.force_pet_state(PET_POKED)

    def _trigger_voice_listen(self) -> None:
        if self._sm.voice_active:
            log.debug("Voice already active — ignoring trigger")
            return
        log.info("Voice interaction triggered by double-click")
        self.voice_worker.trigger_listen()

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() == Qt.LeftButton and self._drag_offset is not None:
            new_pos = event.globalPos() - self._drag_offset
            clamped_x = max(0, min(new_pos.x(), self.screen_width  - self.sprite_width))
            clamped_y = max(0, min(new_pos.y(), self.screen_height - self.sprite_height))
            self.move(clamped_x, clamped_y)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = None

    # ------------------------------------------------------------------
    # Context menu
    # ------------------------------------------------------------------

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)

        mute_action = QAction("Unmute sounds" if self._sound.muted else "Mute sounds", self)
        mute_action.setCheckable(True)
        mute_action.setChecked(self._sound.muted)
        mute_action.triggered.connect(self._toggle_mute)
        menu.addAction(mute_action)

        pause_action = QAction("Resume Friren" if self._paused else "Pause Friren", self)
        pause_action.setCheckable(True)
        pause_action.setChecked(self._paused)
        pause_action.triggered.connect(self._toggle_pause)
        menu.addAction(pause_action)

        talk_action = QAction("Talk to Friren", self)
        talk_action.triggered.connect(self._trigger_voice_listen)
        menu.addAction(talk_action)

        menu.addSeparator()

        quit_action = QAction("Quit", self)
        quit_action.triggered.connect(self._on_quit)
        menu.addAction(quit_action)

        menu.exec_(event.globalPos())

    # ------------------------------------------------------------------
    # Settings slots
    # ------------------------------------------------------------------

    def _toggle_mute(self) -> None:
        self._sound.set_muted(not self._sound.muted)
        log.info("Sound %s", "muted" if self._sound.muted else "unmuted")

    def _toggle_pause(self) -> None:
        self._paused = not self._paused
        self.sensor_worker.set_paused(self._paused)
        log.info("%s", "Paused" if self._paused else "Resumed")

    # ------------------------------------------------------------------
    # Clean shutdown
    # ------------------------------------------------------------------

    def _on_quit(self) -> None:
        log.info("Quit requested — shutting down threads…")
        self.voice_worker.stop()
        self.voice_thread.quit()
        self.voice_thread.wait(3000)

        # SensorWorker owns a QTimer created on its own thread. Qt requires
        # timers to be stopped/destroyed from the thread that created them,
        # so stop() must run as a queued slot call on that thread — calling
        # it directly here (GUI thread) or relying on quit()/wait() alone
        # raises "QObject::killTimer: Timers cannot be stopped from
        # another thread" on Windows.
        #
        # invokeMethod() only POSTS the call; it does not block until it
        # runs. Calling sensor_thread.quit() immediately after would race
        # the posted stop() call and could tear the thread down before the
        # timer is actually stopped — reproducing the exact warning this
        # was meant to fix. A local QEventLoop blocks this method (GUI
        # thread) until stop() has actually completed and emitted
        # `stopped`, with a timeout so shutdown can never hang.
        wait_loop = QEventLoop()
        self.sensor_worker.stopped.connect(wait_loop.quit)
        QMetaObject.invokeMethod(self.sensor_worker, "stop", Qt.QueuedConnection)
        timeout_timer = QTimer()
        timeout_timer.setSingleShot(True)
        timeout_timer.timeout.connect(wait_loop.quit)
        timeout_timer.start(2000)
        wait_loop.exec_()

        self.sensor_thread.quit()
        self.sensor_thread.wait(3000)

        QApplication.instance().quit()

    def closeEvent(self, event) -> None:
        self._on_quit()
        super().closeEvent(event)
