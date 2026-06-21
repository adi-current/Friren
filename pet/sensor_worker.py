"""
pet/sensor_worker.py — Runs sensors.get_sensor_snapshot() on its own
QThread so Win32 calls (GetForegroundWindow, GetLastInputInfo, etc.)
never block the GUI thread's event loop.

This addresses Performance Review finding: "sensor polling calls Win32
APIs synchronously every 3 seconds... could block the animation timer."

Pattern matches VoiceWorker — a QObject moved to a QThread, communicating
back to the GUI thread via a single Qt signal.

Usage (wired up in pet/friren_widget.py)
-----------------------------------------
    self.sensor_thread = QThread()
    self.sensor_worker = SensorWorker(poll_ms=cfg.sensor_poll_ms)
    self.sensor_worker.moveToThread(self.sensor_thread)
    self.sensor_worker.snapshot_ready.connect(self.on_sensor_snapshot)
    self.sensor_thread.started.connect(self.sensor_worker.run)
    self.sensor_thread.start()
"""

from __future__ import annotations

from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot, QTimer

from sensors.sensors import get_sensor_snapshot
from core.logger import get_logger

log = get_logger(__name__)


class SensorWorker(QObject):
    """
    Polls get_sensor_snapshot() on a background thread every poll_ms
    and emits the result. Owns its own QTimer, started once run() is
    called from within the worker thread (via QThread.started).

    Shutdown note
    -------------
    stop() must be invoked as a queued slot call (e.g. via
    QMetaObject.invokeMethod(worker, "stop", Qt.QueuedConnection) or by
    connecting a GUI-thread signal to this slot) so the QTimer is
    stopped from the SAME thread that created it. Calling stop()
    directly from the GUI thread, or relying on QThread.quit() alone
    to tear it down, raises "QObject::killTimer: Timers cannot be
    stopped from another thread" on Windows.

    Because invokeMethod with Qt.QueuedConnection only POSTS the call
    rather than executing it immediately, the caller must wait for the
    `stopped` signal before calling QThread.quit() — otherwise quit()
    can race ahead and tear the thread down before stop() actually runs,
    producing the exact same warning the fix was meant to prevent.
    """

    snapshot_ready = pyqtSignal(dict)
    stopped        = pyqtSignal()

    def __init__(self, poll_ms: int = 3000) -> None:
        super().__init__()
        self._poll_ms = poll_ms
        self._timer: QTimer | None = None
        self._paused = False

    # ------------------------------------------------------------------

    def run(self) -> None:
        """
        Called once the worker has been moved to its thread and the
        thread has started. Creates the QTimer here so it lives on
        the worker thread, not the thread that constructed SensorWorker.
        """
        self._timer = QTimer()
        self._timer.timeout.connect(self._tick)
        self._timer.start(self._poll_ms)
        log.info("SensorWorker started (poll every %dms)", self._poll_ms)

    # ------------------------------------------------------------------

    def _tick(self) -> None:
        if self._paused:
            return
        try:
            snapshot = get_sensor_snapshot()
            self.snapshot_ready.emit(snapshot)
        except Exception as exc:
            log.error("Sensor snapshot error: %s", exc)

    # ------------------------------------------------------------------

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    # ------------------------------------------------------------------

    @pyqtSlot()
    def stop(self) -> None:
        """
        Stop and delete the QTimer from the thread that owns it.
        Connect this as a slot and invoke it via a queued connection
        from the GUI thread — never call it directly cross-thread.

        Emits `stopped` once done so the caller can safely call
        QThread.quit() without racing the queued call.
        """
        if self._timer is not None:
            self._timer.stop()
            self._timer.deleteLater()
            self._timer = None
        log.info("SensorWorker stopped")
        self.stopped.emit()
