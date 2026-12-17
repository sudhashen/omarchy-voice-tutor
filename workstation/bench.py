"""Time the tutor's two speech engines on this machine: voice output (Supertonic) and
transcription (Parakeet). Run with the voice server's Python:  .venv/bin/python bench.py
The spoken test text is synthesised first, then transcribed, so no recording is needed."""
import os, sys, time
import numpy as np, torch, soxr

SHORT = "I found why the voice is slow to start. It has two causes."
LONG = ("Two things. Ensure that there is a script that runs so that this does not happen again. "
        "I don't want the widget to show me an error before we start work, so pick the best solution. "
        "And then second, yes, go ahead with the research and tell me what you find. "
        "There is also a bug in the way the tutor works, so please diagnose that as well.")

def best(fn, n=3):
    out, ts = None, []
    for _ in range(n):
        t = time.perf_counter(); out = fn(); ts.append(time.perf_counter() - t)
    return out, min(ts)

print(f"machine: {os.uname().nodename}, {os.cpu_count()} cpu threads, "
      f"gpu: {torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none'}")

# --- voice output ---
import onnxruntime as ort
from supertonic import TTS
import supertonic.config, supertonic.loader
def tts_run(label, providers):
    supertonic.config.DEFAULT_ONNX_PROVIDERS = providers
    supertonic.loader.DEFAULT_ONNX_PROVIDERS = providers
    tts = TTS(auto_download=True)
    style = tts.get_voice_style(voice_name="M1")
    say = lambda text: tts.synthesize(text=text, lang="en", voice_style=style, speed=1.0)
    say("Warmup"); say(SHORT)
    wav = None
    for name, text in (("one sentence", SHORT), ("long reply", LONG)):
        (wav, _), t = best(lambda: say(text))
        dur = wav.shape[-1] / int(getattr(tts, "sample_rate", 44100))
        print(f"voice  {label:4} {name:12} audio {dur:5.1f}s  made in {t:5.2f}s  ({dur/t:5.1f}x real time)")
    return np.asarray(wav, dtype=np.float32).reshape(-1), int(getattr(tts, "sample_rate", 44100))
wav, sr = tts_run("cpu", ["CPUExecutionProvider"])
if "CUDAExecutionProvider" in ort.get_available_providers():
    try:
        tts_run("gpu", ["CUDAExecutionProvider", "CPUExecutionProvider"])
    except Exception as e:
        print("voice  gpu  failed:", str(e)[:200])
else:
    print("voice  gpu  not available in this onnxruntime build:", ort.get_available_providers())

# --- transcription ---
from nano_parakeet import from_pretrained
audio = soxr.resample(wav, sr, 16000).astype(np.float32)
torch.set_num_threads(int(os.environ.get("THREADS", "4")))
for dev in (["cuda"] if torch.cuda.is_available() else []) + ["cpu"]:
    model = from_pretrained(device=dev)
    model.transcribe(audio[:16000]); model.transcribe(audio)
    for name, clip in (("3 s", audio[:48000]), ("long", audio)):
        text, t = best(lambda: model.transcribe(clip))
        dur = len(clip) / 16000
        print(f"hear   {dev:4} {name:12} audio {dur:5.1f}s  read in {t:5.2f}s  ({dur/t:5.1f}x real time)")
    print("       heard:", str(text)[:90])
    del model
