"""
core/config.py — Centralised configuration for Friren.

All tuneable constants live here. Values are loaded from friren.toml in
the project root (if it exists); missing keys fall back to the defaults
defined in _DEFAULTS below so the app always runs out of the box.

Usage
-----
    from core.config import cfg
    print(cfg.whisper_model)       # "small"
    print(cfg.similarity_threshold) # 0.75

To override at runtime (tests or CLI flags):
    cfg.similarity_threshold = 0.80

friren.toml example
-------------------
    [voice]
    whisper_model       = "small"
    ollama_model        = "phi3"
    voice_model         = "en_US-amy-medium.onnx"
    sample_rate         = 16000
    vad_silence_ms      = 800
    vad_max_seconds     = 10
    similarity_threshold = 0.75
    voice_profile_path  = "voice_profile.npy"

    [llm]
    system_prompt = "Your name is Friren..."
    history_turns = 6

    [pet]
    sensor_poll_ms         = 3000
    idle_sleep_threshold_s = 600
    annoy_switch_count     = 10
    annoy_window_s         = 60
    yawn_duration_ms       = 3000
    poked_duration_ms      = 1200

    [paths]
    sprites_dir = "assets/sprites"
    sounds_dir  = "assets/sounds"
    db_path     = "friren.db"
    log_path    = "friren.log"
"""

from __future__ import annotations

import os
import sys

# ---------------------------------------------------------------------------
# Optional TOML loader — stdlib tomllib (Python 3.11+) or tomli fallback
# ---------------------------------------------------------------------------
try:
    import tomllib  # Python 3.11+
except ImportError:
    try:
        import tomli as tomllib  # pip install tomli
    except ImportError:
        tomllib = None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Defaults
# ---------------------------------------------------------------------------
_DEFAULTS: dict = {
    # ── voice pipeline ──────────────────────────────────────────────────────
    "whisper_model":        "small",
    "whisper_device":       "cpu",       # "cuda" if GPU available
    "whisper_compute_type": "int8",
    "whisper_initial_prompt": "The assistant's name is Friren.",
    "ollama_model":         "phi3",
    "voice_model":          "en_US-amy-medium.onnx",
    "sample_rate":          16000,
    "vad_silence_ms":       800,         # ms of silence before recording stops
    "vad_max_seconds":      10,          # hard cap on recording length
    "vad_energy_threshold": 300,         # RMS threshold for voice activity
    "similarity_threshold": 0.75,
    "voice_profile_path":   "voice_profile.npy",

    # ── LLM ─────────────────────────────────────────────────────────────────
    "system_prompt": (
        "Your name is Friren. You are a friendly, helpful desktop assistant. "
        "You must ALWAYS refer to yourself as Friren — never any other name. "
        "If someone asks your name, always say 'My name is Friren.' "
        "Keep every reply to a maximum of 2 short sentences. "
        "Never write long paragraphs. You are speaking aloud, so be concise."
    ),
    "history_turns": 6,   # number of (user, assistant) pairs kept in context

    # ── pet behaviour ────────────────────────────────────────────────────────
    "sensor_poll_ms":          3000,
    "idle_sleep_threshold_s":  600,
    "annoy_switch_count":      10,
    "annoy_window_s":          60,
    "yawn_duration_ms":        3000,
    "poked_duration_ms":       1200,

    # ── paths ────────────────────────────────────────────────────────────────
    "sprites_dir": "assets/sprites",
    "sounds_dir":  "assets/sounds",
    "db_path":     "friren.db",
    "log_path":    "friren.log",

    # ── pronunciation overrides for TTS ──────────────────────────────────────
    # Mapping of written form → phonetic spelling passed to Piper.
    "pronunciation_map": {
        "Friren": "Freerin",
    },
}


# ---------------------------------------------------------------------------
# Config class
# ---------------------------------------------------------------------------
class _Config:
    """
    Flat attribute-access config object.
    Loads friren.toml from the project root, then falls back to _DEFAULTS.
    All keys from all [sections] in the TOML are flattened into a single
    namespace (section names are stripped) so access is always cfg.key.
    """

    def __init__(self) -> None:
        merged: dict = dict(_DEFAULTS)

        toml_path = self._find_toml()
        if toml_path and tomllib is not None:
            try:
                with open(toml_path, "rb") as fh:
                    data = tomllib.load(fh)
                # Flatten all sections into one dict
                for section_values in data.values():
                    if isinstance(section_values, dict):
                        merged.update(section_values)
                    # top-level scalar keys (no section) also merged
                merged.update(
                    {k: v for k, v in data.items() if not isinstance(v, dict)}
                )
            except Exception as exc:
                print(f"[config] WARNING: could not load friren.toml: {exc}")

        for key, value in merged.items():
            object.__setattr__(self, key, value)

    # ------------------------------------------------------------------
    @staticmethod
    def _find_toml() -> str | None:
        """
        Search for friren.toml starting from the script's directory
        and walking up to the filesystem root.
        """
        start = os.path.dirname(os.path.abspath(sys.argv[0]))
        current = start
        for _ in range(5):
            candidate = os.path.join(current, "friren.toml")
            if os.path.isfile(candidate):
                return candidate
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
        return None

    # ------------------------------------------------------------------
    def dump(self) -> dict:
        """Return all config values as a plain dict (useful for logging)."""
        return {k: v for k, v in self.__dict__.items() if not k.startswith("_")}


# Singleton — import and use anywhere with:  from core.config import cfg
cfg = _Config()
