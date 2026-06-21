"""
voice/transcriber.py — Faster-Whisper speech-to-text wrapper.

Accepts a numpy int16 audio array (in-memory, no temp file).
Returns a transcript string.

The model is loaded once (lazy) and reused across calls.

Usage
-----
    from voice.transcriber import Transcriber
    t = Transcriber(cfg)
    text = t.transcribe(audio_np)   # numpy int16 1-D array
"""

from __future__ import annotations

import numpy as np

from core.config import cfg as default_cfg
from core.logger import get_logger

log = get_logger(__name__)


class Transcriber:
    def __init__(self, cfg=None) -> None:
        self._cfg   = cfg or default_cfg
        self._model = None

    # ------------------------------------------------------------------

    def load(self) -> None:
        """Pre-load the Whisper model. Safe to call multiple times."""
        self._get_model()

    # ------------------------------------------------------------------

    def transcribe(self, audio: np.ndarray) -> str:
        """
        Transcribe audio to text.

        Parameters
        ----------
        audio : np.ndarray
            1-D int16 numpy array at 16 kHz.

        Returns
        -------
        str
            Transcript string, stripped. Empty string if nothing heard.
        """
        if len(audio) == 0:
            return ""

        try:
            # faster-whisper accepts float32 in [-1, 1]
            audio_f32 = audio.astype(np.float32) / 32768.0
            model     = self._get_model()
            segments, _ = model.transcribe(
                audio_f32,
                language="en",
                initial_prompt=self._cfg.whisper_initial_prompt,
                beam_size=5,
            )
            text = " ".join(seg.text for seg in segments).strip()
            log.debug("Transcript: %r", text)
            return text
        except Exception as exc:
            log.error("Transcription error: %s", exc)
            return ""

    # ------------------------------------------------------------------

    def _get_model(self):
        if self._model is None:
            log.info(
                "Loading Whisper model '%s' on %s/%s…",
                self._cfg.whisper_model,
                self._cfg.whisper_device,
                self._cfg.whisper_compute_type,
            )
            from faster_whisper import WhisperModel
            self._model = WhisperModel(
                self._cfg.whisper_model,
                device=self._cfg.whisper_device,
                compute_type=self._cfg.whisper_compute_type,
            )
            log.info("Whisper ready")
        return self._model
