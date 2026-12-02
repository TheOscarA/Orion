"""
stt_test.py — Google vs Parakeet speech recognition, on the same recording
(standalone, not part of Orion)
──────────────────────────────────────────────────────────────────────────
Press Enter, say something, and both recognisers transcribe exactly the
same audio. You'll see what each heard and how long each took.

  • Google     — what Orion uses now (needs internet)
  • Parakeet   — NVIDIA's offline model, runs on your CPU (not the GPU)

Setup (once):   pip install sherpa-onnx SpeechRecognition pyaudio numpy
Run:            python stt_test.py

The Parakeet model (~480 MB download, ~660 MB unpacked) is saved once into
".orion_voices\\stt" in your user folder — not into your project.
Listening uses the same settings as Orion (1.2 s pause, sensitivity 300).
"""

import os
import statistics
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

import numpy as np
import speech_recognition as sr

MODEL_NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
MODEL_URL  = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL_NAME}.tar.bz2"
STT_DIR    = Path.home() / ".orion_voices" / "stt"
MODEL_DIR  = STT_DIR / MODEL_NAME


def get_model() -> Path:
    if (MODEL_DIR / "tokens.txt").exists():
        return MODEL_DIR
    STT_DIR.mkdir(parents=True, exist_ok=True)
    archive = STT_DIR / f"{MODEL_NAME}.tar.bz2"
    print("Downloading Parakeet (~480 MB, once) …")

    def progress(blocks, size, total):
        if total > 0:
            pct = min(100, blocks * size * 100 // total)
            print(f"\r  {pct:3d}%", end="", flush=True)

    urllib.request.urlretrieve(MODEL_URL, archive, progress)
    print("\nUnpacking …")
    with tarfile.open(archive, "r:bz2") as tar:
        tar.extractall(STT_DIR, filter="data")
    archive.unlink()
    return MODEL_DIR


def load_parakeet():
    import sherpa_onnx
    m = get_model()
    t = time.perf_counter()
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(m / "encoder.int8.onnx"),
        decoder=str(m / "decoder.int8.onnx"),
        joiner=str(m / "joiner.int8.onnx"),
        tokens=str(m / "tokens.txt"),
        model_type="nemo_transducer",
        num_threads=max(1, min(4, (os.cpu_count() or 2) // 2)),
    )
    print(f"Parakeet loaded in {time.perf_counter() - t:.1f}s (Orion would do this once at startup)\n")
    return rec


def parakeet_text(rec, audio: sr.AudioData) -> tuple[str, float]:
    raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
    samples = np.frombuffer(raw, np.int16).astype(np.float32) / 32768
    t = time.perf_counter()
    stream = rec.create_stream()
    stream.accept_waveform(16000, samples)
    rec.decode_stream(stream)
    return stream.result.text.strip(), time.perf_counter() - t


def google_text(r: sr.Recognizer, audio: sr.AudioData) -> tuple[str, float]:
    t = time.perf_counter()
    try:
        text = r.recognize_google(audio, language="en-GB")
    except sr.UnknownValueError:
        text = "(couldn't make it out)"
    except sr.RequestError as e:
        text = f"(failed — {e})"
    return text, time.perf_counter() - t


def main():
    rec = load_parakeet()

    r = sr.Recognizer()                       # same settings as Orion
    r.pause_threshold = 1.2
    r.non_speaking_duration = 1.0
    r.dynamic_energy_threshold = True

    times = {"Google": [], "Parakeet": []}
    print("Press Enter, then speak. Type q then Enter to finish.\n")
    while True:
        if input("▶ Ready? ").strip().lower() in ("q", "quit", "exit"):
            break
        r.energy_threshold = 300
        with sr.Microphone() as source:
            print("  Listening…")
            try:
                audio = r.listen(source, timeout=8, phrase_time_limit=None)
            except sr.WaitTimeoutError:
                print("  (didn't hear anything)\n")
                continue
        length = len(audio.get_raw_data()) / (audio.sample_rate * audio.sample_width)

        g_text, g_time = google_text(r, audio)
        p_text, p_time = parakeet_text(rec, audio)
        if not g_text.startswith("("):
            times["Google"].append(g_time)
        times["Parakeet"].append(p_time)

        print(f"  ({length:.1f}s of audio)")
        print(f"  Google   {g_time:5.2f}s  {g_text}")
        print(f"  Parakeet {p_time:5.2f}s  {p_text}\n")

    print("── Summary: time to transcribe ──")
    for name, t in times.items():
        if t:
            print(f"  {name:9s} average {statistics.mean(t):.2f}s   "
                  f"fastest {min(t):.2f}s   slowest {max(t):.2f}s   ({len(t)} phrases)")
    print("\nFor accuracy, compare the two transcripts above with what you actually said.\n")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
    