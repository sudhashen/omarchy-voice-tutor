#!/usr/bin/env python3
"""Pre-record short spoken prompts in the tutor's own voice (Supertonic, voice M1)."""
import wave
import numpy as np
from supertonic import TTS

PHRASES = {
    "nothing_heard.wav": "I didn't hear anything. Tap right control, and try again.",
}
tts = TTS(auto_download=True)
voice = tts.get_voice_style(voice_name="M1")
rate = int(getattr(tts, "sample_rate", 44100))
for name, text in PHRASES.items():
    wav, _ = tts.synthesize(text=text, lang="en", voice_style=voice, speed=1.0)
    pcm = (np.clip(np.asarray(wav, dtype=np.float32).squeeze(), -1, 1) * 32767).astype("<i2")
    with wave.open(name, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    print(name, f"{len(pcm)/rate:.1f}s")
