# Friren

A local-first desktop AI companion: an animated character that lives on
your screen, reacts to what you're doing, and can hold real voice
conversations — fully offline, no cloud APIs.

Speech-to-text (Faster-Whisper), reasoning (Phi-3 via Ollama), and
text-to-speech (Piper) all run locally on your machine. Speaker
verification means only your enrolled voice triggers a response.

## Features

- Animated desktop pet with 11 visual states (idle, walking, sleeping,
  yawning, annoyed, listening, thinking, speaking, poked, sitting, cheering)
- Voice-activated conversation — double-click to talk, she listens,
  thinks, and replies out loud
- Speaker verification — only responds to your enrolled voice
- Expandable command system (open apps, check the time, etc.) — adding
  a new command is a few lines in `plugins/`
- Conversation memory across turns (SQLite-backed)
- Fully local — no data leaves your machine

## Requirements

- Windows (sensor module currently targets Win32 APIs; other platforms
  will run with reduced sensing)
- Python 3.11–3.12 recommended (PyTorch wheel availability on newer
  Python versions can be inconsistent)
- [Ollama](https://ollama.com) installed and running locally
- ~2GB disk space for models

## Setup

### 1. Clone and install dependencies

```
git clone https://github.com/YOUR_USERNAME/friren.git
cd friren
pip install -r requirements.txt
```

### 2. Pull a local LLM via Ollama

```
ollama pull phi3
```

(Or a faster/smaller alternative — see `friren.toml` to change the model.)

### 3. Download a Piper voice model

Friren needs two files from a [Piper voice](https://github.com/rhasspy/piper/blob/master/VOICES.md),
placed in the project root:

```
en_US-amy-medium.onnx
en_US-amy-medium.onnx.json
```

Download both from the [Piper voices repository](https://huggingface.co/rhasspy/piper-voices).
To use a different voice, update `voice_model` in `friren.toml` to match.

### 4. Enroll your voice

```
python enroll.py
```

This records 10 short clips and builds `voice_profile.npy`, used for
speaker verification so Friren only responds to you.

### 5. Run it

```
python main.py
```

Double-click the sprite to start a voice interaction. Single-click
pokes her. Right-click for the settings menu (mute, pause, quit).

## Project structure

```
friren/
├── core/           state machine, config, logging, memory (no Qt dependency)
├── voice/          STT, TTS, LLM, speaker verification, the voice pipeline worker
├── pet/            the QWidget, sprite animator, sound engine, sensor thread
├── plugins/         self-registering voice commands
├── sensors/        OS activity sensing (idle time, active window, time of day)
├── assets/sprites/ character artwork (PNG, named Friren_<state>_<n>.png)
└── main.py          entry point
```

## Configuration

All tunables live in `friren.toml` — similarity threshold for speaker
verification, model choice, sensor polling rate, behavior timings, and
more. No code changes needed for most adjustments.

## Adding a new command

```python
# plugins/my_commands.py
from plugins.base import command

@command(keywords=["spotify"], action_words={"open", "launch", "play"})
def open_spotify() -> str:
    import subprocess
    subprocess.Popen(["spotify"], shell=False)
    return "Opening Spotify."
```

Drop the file in `plugins/` — it's auto-discovered at startup.

## Adding new visual states

Add `Friren_<state>_<n>.png` files to `assets/sprites/` (numbered frames,
same canvas size/anchor as existing sprites) and reference the state
name in `core/state_machine.py`.

## Known limitations

- CPU-only inference is slow (several seconds to tens of seconds per
  reply depending on model size and hardware) — see `friren.toml` to
  try a smaller/faster Ollama model
- Sensor module (idle time, active window) is Windows-only currently
- Fixed canvas size sprites only — no dynamic scaling yet

## License

MIT — see `LICENSE`.
