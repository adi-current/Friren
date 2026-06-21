"""
voice/speaker.py — Piper TTS wrapper.

Synthesises text to audio entirely in memory (no temp .wav files).
Plays audio via sounddevice.

Pronunciation overrides (e.g. Friren → Freerin) are applied from
cfg.pronunciation_map before synthesis.

The Piper voice model is loaded once (lazy) and reused.

Usage
-----
    from voice.speaker import Speaker
    spk = Speaker(cfg)
    spk.speak("Hello, my name is Friren.")
"""

from __future__ import annotations

import os

import numpy as np
import sounddevice as sd

from core.config import cfg as default_cfg
from core.logger import get_logger

log = get_logger(__name__)


class Speaker:
    def __init__(self, cfg=None) -> None:
        self._cfg   = cfg or default_cfg
        self._voice = None

    # ------------------------------------------------------------------

    def load(self) -> None:
        """Pre-load the Piper voice model. Safe to call multiple times."""
        self._get_voice()

    # ------------------------------------------------------------------

    def speak(self, text: str) -> None:
        """
        Synthesise and play text.  Blocks until audio playback completes.

        Applies pronunciation_map substitutions before synthesis.
        Returns immediately (silently) if the voice model is unavailable.
        """
        text = self._apply_pronunciation(text)

        try:
            voice = self._get_voice()
            if voice is None:
                log.error("No voice model loaded — cannot speak")
                return

            # synthesize() yields AudioChunk objects with .audio_int16_array
            chunks = list(voice.synthesize(text))
            if not chunks:
                log.warning("TTS produced no audio for: %r", text[:40])
                return

            audio       = np.concatenate([c.audio_int16_array for c in chunks])
            sample_rate = chunks[0].sample_rate

            sd.play(audio, samplerate=sample_rate)
            sd.wait()
            log.debug("Spoke %d samples at %d Hz", len(audio), sample_rate)

        except Exception as exc:
            log.error("TTS error: %s", exc)

    # ------------------------------------------------------------------

    def _apply_pronunciation(self, text: str) -> str:
        pron_map: dict = getattr(self._cfg, "pronunciation_map", {})
        for written, phonetic in pron_map.items():
            text = text.replace(written, phonetic)
        return text

    def _get_voice(self):
        if self._voice is not None:
            return self._voice

        model_path = os.path.abspath(self._cfg.voice_model)
        config_path = model_path + ".json"

        if not os.path.isfile(model_path):
            log.error("Piper voice model not found: %s", model_path)
            return None
        if not os.path.isfile(config_path):
            log.error("Piper voice config not found: %s", config_path)
            return None

        log.info("Loading Piper voice model: %s…", model_path)
        try:
            from piper import PiperVoice
            # Pass config_path explicitly rather than relying on Piper's
            # auto-derivation (model_path + ".json"), which can fail to
            # resolve depending on the working directory the process was
            # launched from.
            self._voice = PiperVoice.load(model_path, config_path=config_path)
            log.info("Piper voice ready")
        except Exception as exc:
            log.error("Failed to load Piper model: %s", exc)
            return None

        return self._voice
