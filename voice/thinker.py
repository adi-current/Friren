"""
voice/thinker.py — LLM reasoning wrapper (Ollama / Phi-3).

Maintains no state itself — conversation history is injected from
core.memory.Memory by the caller (VoiceWorker).

Includes graceful error handling: if Ollama is unreachable or returns
an error, a friendly fallback reply is returned instead of crashing.

Usage
-----
    from voice.thinker import Thinker
    thinker = Thinker(cfg)
    reply = thinker.think(
        user_text="What time is it?",
        history=[{"role": "user", "content": "..."}, ...]
    )
"""

from __future__ import annotations

from core.config import cfg as default_cfg
from core.logger import get_logger

log = get_logger(__name__)

_FALLBACK_REPLIES = [
    "Sorry, I'm having trouble thinking right now. Try again in a moment.",
    "My brain seems a little foggy. Give me a second.",
    "I couldn't reach my thinking module. Please try again.",
]
_fallback_idx = 0


def _fallback() -> str:
    global _fallback_idx
    reply = _FALLBACK_REPLIES[_fallback_idx % len(_FALLBACK_REPLIES)]
    _fallback_idx += 1
    return reply


class Thinker:
    def __init__(self, cfg=None) -> None:
        self._cfg = cfg or default_cfg

    # ------------------------------------------------------------------

    def think(self, user_text: str, history: list[dict] | None = None) -> str:
        """
        Send user_text to the LLM with optional conversation history.

        Parameters
        ----------
        user_text : str
            The user's transcribed speech.
        history : list[dict] | None
            List of {"role": ..., "content": ...} dicts (from Memory).
            The system prompt is prepended automatically.

        Returns
        -------
        str
            The LLM's reply, stripped.
        """
        messages = [{"role": "system", "content": self._cfg.system_prompt}]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": user_text})

        try:
            import ollama
            response = ollama.chat(
                model=self._cfg.ollama_model,
                messages=messages,
            )
            reply = response["message"]["content"].strip()
            log.debug("LLM reply: %r", reply[:80])
            return reply
        except Exception as exc:
            log.error("LLM error (%s): %s", type(exc).__name__, exc)
            return _fallback()
