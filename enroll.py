"""
enroll.py — One-time voice enrollment for Friren speaker verification.

Run this ONCE to create voice_profile.npy. After that, the voice
pipeline will only respond to your voice.

    python enroll.py

Records 10 short clips covering different voice energies and sentence
lengths; embeddings are averaged into one robust profile vector.
"""

from __future__ import annotations

import numpy as np
import sounddevice as sd
from resemblyzer import VoiceEncoder, preprocess_wav

from core.config import cfg
from core.logger import get_logger

log = get_logger(__name__)

SAMPLE_RATE    = cfg.sample_rate
RECORD_SECONDS = 5
PROFILE_PATH   = cfg.voice_profile_path

PROMPTS = [
    "Say: 'Hello Friren, my name is Adi and I am your user.'",
    "Say: 'Open VS Code and show me the time please.'",
    "Say: 'Friren is my desktop assistant and only listens to me.'",
    "Say: 'Hey Friren, what time is it right now?'",
    "Say: 'Launch the file explorer and open my projects folder.'",
    "Say: 'Friren, can you help me with my studies today?'",
    "Say: 'What is the date today, and what should I work on?'",
    "Say: 'I am a second year electronics and telecommunication student.'",
    "Say: 'Friren please open Chrome and help me search for something.'",
    "Say: 'Open notepad. What time is it. Launch VS Code.'",
]


def record_clip(prompt: str, index: int, total: int) -> np.ndarray:
    input(
        f"\nClip {index} of {total}\n{prompt}\n"
        f"Press Enter when ready, then speak for {RECORD_SECONDS}s..."
    )
    print("Recording... speak now!")
    audio = sd.rec(
        int(RECORD_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
    )
    sd.wait()
    print("Done.")

    audio_f32 = audio.flatten().astype(np.float32) / 32768.0
    return preprocess_wav(audio_f32, source_sr=SAMPLE_RATE)


def main() -> None:
    print("Friren voice enrollment -- 10 sample version")
    print("=" * 45)
    print("Speak clearly in your normal voice, at normal volume.")
    print("Do this in the same room you'll normally use Friren.\n")

    encoder    = VoiceEncoder()
    embeddings = []

    for i, prompt in enumerate(PROMPTS, 1):
        wav   = record_clip(prompt, i, len(PROMPTS))
        embed = encoder.embed_utterance(wav)
        embeddings.append(embed)
        print(f"  Clip {i} processed. ({len(PROMPTS) - i} remaining)\n")

    profile = np.mean(embeddings, axis=0)
    np.save(PROFILE_PATH, profile)

    print(f"Voice profile saved to: {PROFILE_PATH}")
    print("Run main.py — only your voice will trigger Friren.")
    print(f"\nCurrent similarity threshold: {cfg.similarity_threshold}")
    print("  Raise it in friren.toml if strangers get through.")
    print("  Lower it if your own voice is being rejected.")


if __name__ == "__main__":
    main()
