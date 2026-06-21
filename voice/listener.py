"""
voice/listener.py — VAD-gated microphone recording.

Replaces the fixed 5-second recording window with energy-based
Voice Activity Detection (VAD):

  1. Record in small chunks (50 ms).
  2. Calculate RMS energy of each chunk.
  3. Start capturing when energy exceeds vad_energy_threshold.
  4. Stop when silence lasts >= vad_silence_ms after speech was detected.
  5. Hard cap at vad_max_seconds regardless.

Result: a 16 kHz mono int16 numpy array ready for Whisper.

No temp files — audio stays in memory.

Usage
-----
    from voice.listener import Listener
    listener = Listener(cfg)
    audio_np = listener.record()   # blocks until speech + silence detected
"""

from __future__ import annotations

import numpy as np
import sounddevice as sd

from core.config import cfg as default_cfg
from core.logger import get_logger

log = get_logger(__name__)

_CHUNK_MS   = 50                          # ms per polling chunk
_CHANNELS   = 1
_DTYPE      = "int16"


class Listener:
    """
    VAD-gated microphone recorder.

    Parameters are read from the config object passed at construction;
    defaults come from core.config.cfg.
    """

    def __init__(self, cfg=None) -> None:
        self._cfg = cfg or default_cfg
        self._sample_rate      = self._cfg.sample_rate
        self._energy_threshold = self._cfg.vad_energy_threshold
        self._silence_ms       = self._cfg.vad_silence_ms
        self._max_seconds      = self._cfg.vad_max_seconds
        self._chunk_samples    = int(self._sample_rate * _CHUNK_MS / 1000)

    # ------------------------------------------------------------------

    def record(self) -> np.ndarray:
        """
        Block until the user speaks and then falls silent.
        Returns a 1-D int16 numpy array at self._sample_rate Hz.
        If no speech is detected within vad_max_seconds, returns
        whatever was captured (may be silence — caller should check).
        """
        sr             = self._sample_rate
        chunk_samples  = self._chunk_samples
        silence_chunks = max(1, int(self._silence_ms / _CHUNK_MS))
        max_chunks     = int(self._max_seconds * 1000 / _CHUNK_MS)

        frames:         list[np.ndarray] = []
        speech_started: bool  = False
        silent_count:   int   = 0

        log.debug(
            "Listening — threshold=%d, silence=%dms, max=%ds",
            self._energy_threshold,
            self._silence_ms,
            self._max_seconds,
        )

        with sd.InputStream(
            samplerate=sr,
            channels=_CHANNELS,
            dtype=_DTYPE,
            blocksize=chunk_samples,
        ) as stream:
            for _ in range(max_chunks):
                chunk, _ = stream.read(chunk_samples)
                chunk_1d = chunk[:, 0] if chunk.ndim == 2 else chunk

                rms = self._rms(chunk_1d)

                if rms >= self._energy_threshold:
                    speech_started = True
                    silent_count   = 0
                    frames.append(chunk_1d.copy())
                elif speech_started:
                    frames.append(chunk_1d.copy())
                    silent_count += 1
                    if silent_count >= silence_chunks:
                        log.debug("VAD: silence detected — stopping")
                        break

        if not frames:
            log.debug("VAD: no speech detected — returning empty buffer")
            return np.zeros(0, dtype=np.int16)

        audio = np.concatenate(frames)
        duration = len(audio) / sr
        log.debug("VAD: captured %.2fs of audio (%d samples)", duration, len(audio))
        return audio

    # ------------------------------------------------------------------

    @staticmethod
    def _rms(chunk: np.ndarray) -> float:
        """Root-mean-square energy of a chunk."""
        if len(chunk) == 0:
            return 0.0
        return float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2)))
