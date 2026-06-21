"""
voice/verifier.py — Speaker verification wrapper.

Uses resemblyzer to compare a recorded audio clip against the
enrolled voice profile (voice_profile.npy).

Returns True  → authorised speaker, proceed.
Returns True  → no profile enrolled yet (graceful open mode).
Returns False → unauthorised speaker, ignore turn.

The encoder model is loaded once (lazy) and reused.

Usage
-----
    from voice.verifier import Verifier
    v = Verifier(cfg)
    v.load()                        # optional pre-load; happens on first call otherwise
    ok = v.verify(audio_np)         # numpy int16 array
"""

from __future__ import annotations

import os

import numpy as np

from core.config import cfg as default_cfg
from core.logger import get_logger

log = get_logger(__name__)


class Verifier:
    def __init__(self, cfg=None) -> None:
        self._cfg      = cfg or default_cfg
        self._encoder  = None
        self._profile: np.ndarray | None = None
        self._profile_loaded = False

    # ------------------------------------------------------------------

    def load(self) -> None:
        """Pre-load encoder and profile. Safe to call multiple times."""
        self._get_encoder()
        self._get_profile()

    # ------------------------------------------------------------------

    def verify(self, audio: np.ndarray) -> bool:
        """
        Return True if audio matches the enrolled profile.
        Returns True automatically if no profile file exists.

        Parameters
        ----------
        audio : np.ndarray
            1-D int16 array at 16 kHz (same format as Listener.record()).
        """
        profile = self._get_profile()
        if profile is None:
            log.warning("No voice profile — speaker verification disabled")
            return True

        if len(audio) == 0:
            log.debug("Verifier: empty audio — rejecting")
            return False

        try:
            from resemblyzer import preprocess_wav
            # resemblyzer wants float32 in [-1, 1]
            audio_f32 = audio.astype(np.float32) / 32768.0
            wav       = preprocess_wav(audio_f32, source_sr=self._cfg.sample_rate)
            encoder   = self._get_encoder()
            embed     = encoder.embed_utterance(wav)
            similarity = float(
                np.dot(embed, profile)
                / (np.linalg.norm(embed) * np.linalg.norm(profile) + 1e-9)
            )
            log.debug(
                "Speaker similarity: %.3f (threshold: %.2f)",
                similarity,
                self._cfg.similarity_threshold,
            )
            return similarity >= self._cfg.similarity_threshold
        except Exception as exc:
            log.error("Speaker verification error: %s — allowing through", exc)
            return True   # fail-open: don't block on library errors

    # ------------------------------------------------------------------

    def _get_encoder(self):
        if self._encoder is None:
            log.info("Loading voice encoder (resemblyzer)…")
            from resemblyzer import VoiceEncoder
            self._encoder = VoiceEncoder()
            log.info("Voice encoder ready")
        return self._encoder

    def _get_profile(self) -> np.ndarray | None:
        if self._profile_loaded:
            return self._profile
        self._profile_loaded = True
        path = self._cfg.voice_profile_path
        if not os.path.isfile(path):
            log.warning("Voice profile not found: %s", path)
            self._profile = None
            return None
        self._profile = np.load(path)
        log.info("Voice profile loaded from %s", path)
        return self._profile

    def reload_profile(self) -> None:
        """Force a reload (e.g. after re-enrollment)."""
        self._profile_loaded = False
        self._profile = None
        self._get_profile()
