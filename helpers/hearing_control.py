"""
ORION MK2 — hearing_control.py
────────────────────────────────────────────────────────────
Turns recorded speech into text.

  • Main ear: Google speech recognition (online).
  • Offline ear: NVIDIA Parakeet, running on the CPU (not the GPU, so it
    never competes with Qwen for VRAM). If Google fails because of a
    connection problem, Orion switches to Parakeet, says so once, and
    retries Google every few minutes — switching back quietly.
  • "Couldn't make it out" (noise, mumbling) is NOT a failure and never
    triggers the switch.

The Parakeet model (~480 MB download, ~660 MB unpacked) is downloaded at
startup while there's internet, into ~/.orion_voices/stt. To keep Orion
light it's only loaded into memory the first time it's needed (~2 s).
────────────────────────────────────────────────────────────
"""

import os
import re
import tarfile
import time
import urllib.request
from pathlib import Path
from threading import Lock, Thread

import speech_recognition as sr

# ──────────────────────────────────────────────────────────
# SETTINGS
# ──────────────────────────────────────────────────────────
OFFLINE_EAR       = "fallback"   # "fallback" (Google first), "always" (Parakeet only), "off"
PRELOAD           = False        # True = load Parakeet at startup (faster first switch, more RAM)
GOOGLE_RETRY_AFTER = 180         # seconds offline before trying Google again
LANGUAGE          = "en-GB"

SWITCH_ANNOUNCEMENT = "I've lost my connection, sir. Switching to offline hearing."

MODEL_NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
MODEL_URL  = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{MODEL_NAME}.tar.bz2"
STT_DIR    = Path.home() / ".orion_voices" / "stt"
MODEL_DIR  = STT_DIR / MODEL_NAME

# ──────────────────────────────────────────────────────────
# STATE
# ──────────────────────────────────────────────────────────
_mode      = "online"
_retry_at  = 0.0
_on_mode   = None
_rec       = None
_rec_lock  = Lock()
_download  = Lock()


def init(on_mode_change=None):
    """Call once at startup."""
    global _on_mode
    _on_mode = on_mode_change
    if OFFLINE_EAR == "off":
        return
    def prepare():
        if _ensure_downloaded() and (PRELOAD or OFFLINE_EAR == "always"):
            _load()
    Thread(target=prepare, daemon=True).start()


def current_mode() -> str:
    return "offline" if (OFFLINE_EAR == "always" or _mode == "offline") else "online"


# ──────────────────────────────────────────────────────────
# PARAKEET
# ──────────────────────────────────────────────────────────
def _ensure_downloaded() -> bool:
    with _download:
        if (MODEL_DIR / "tokens.txt").exists():
            return True
        try:
            STT_DIR.mkdir(parents=True, exist_ok=True)
            archive = STT_DIR / f"{MODEL_NAME}.tar.bz2"
            print("[Ear] Downloading offline ear (Parakeet, ~480 MB, once) …")
            part = archive.with_name(archive.name + ".part")
            urllib.request.urlretrieve(MODEL_URL, part)
            os.replace(part, archive)
            print("[Ear] Unpacking …")
            with tarfile.open(archive, "r:bz2") as tar:
                tar.extractall(STT_DIR, filter="data")
            archive.unlink()
            print("[Ear] Offline ear ready.")
            return True
        except Exception as e:
            print(f"[Ear] Couldn't get the offline ear: {type(e).__name__}: {e}")
            return False


def _load():
    global _rec
    with _rec_lock:
        if _rec is not None:
            return _rec
        try:
            import sherpa_onnx
        except ImportError:
            print("[Ear] Offline ear needs: pip install sherpa-onnx numpy")
            return None
        if not _ensure_downloaded():
            return None
        t = time.perf_counter()
        _rec = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(MODEL_DIR / "encoder.int8.onnx"),
            decoder=str(MODEL_DIR / "decoder.int8.onnx"),
            joiner=str(MODEL_DIR / "joiner.int8.onnx"),
            tokens=str(MODEL_DIR / "tokens.txt"),
            model_type="nemo_transducer",
            num_threads=max(1, min(4, (os.cpu_count() or 2) // 2)),
        )
        print(f"[Ear] Offline ear loaded in {time.perf_counter() - t:.1f}s")
        return _rec


def _parakeet(audio: sr.AudioData) -> str | None:
    import numpy as np
    rec = _load()
    if rec is None:
        return None
    raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
    t = time.perf_counter()
    stream = rec.create_stream()
    stream.accept_waveform(16000, np.frombuffer(raw, np.int16).astype(np.float32) / 32768)
    rec.decode_stream(stream)
    text = tidy(stream.result.text)
    print(f"[Ear] Parakeet {time.perf_counter() - t:.2f}s")
    return text or None


# ──────────────────────────────────────────────────────────
# NUMBERS: "volume to thirty" -> "volume to 30" (like Google does)
# ──────────────────────────────────────────────────────────
_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
          "seven": 7, "eight": 8, "nine": 9}
_TEENS = {"ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
          "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS  = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
          "seventy": 70, "eighty": 80, "ninety": 90}
# A lone small number only becomes a digit before one of these ("five minutes",
# "three percent") — so "no one" or "the first one" are left alone.
_UNIT_AFTER = re.compile(r"(?:minute|second|hour|day|week|percent|per cent|degree|times|"
                         r"plus|minus|divided|multiplied|x|am|pm|o'clock)", re.I)
# …or after a maths word ("two plus two", "ten divided by two")
_OP_BEFORE = re.compile(r"(?:plus|minus|times|by|x|over|of|and|percent)\s*$", re.I)
_WORD = r"(?:" + "|".join(list(_UNITS) + list(_TEENS) + list(_TENS)) + r"|hundred|thousand)"
_NUMBER_RUN = re.compile(rf"\b{_WORD}(?:(?:\s+and\s+|[\s-]+){_WORD})*\b", re.I)


def _run_value(words: list[str]) -> int | None:
    total, current = 0, 0
    for w in words:
        # "twenty twenty six" / "nineteen eighty four" are years, not 46 / 103
        if w in _TEENS or w in _TENS:
            if 0 < current < 100 and (current >= 10 or w in _TENS and current % 10):
                current *= 100
        if w in _UNITS:   current += _UNITS[w]
        elif w in _TEENS: current += _TEENS[w]
        elif w in _TENS:  current += _TENS[w]
        elif w == "hundred":
            current = (current or 1) * 100
        elif w == "thousand":
            total += (current or 1) * 1000
            current = 0
        else:
            return None
    return total + current


def words_to_digits(text: str) -> str:
    def swap(m):
        words = [w for w in re.split(r"[\s-]+", m.group(0).lower()) if w and w != "and"]
        value = _run_value(words)
        if value is None:
            return m.group(0)
        single_small = len(words) == 1 and words[0] in _UNITS
        if single_small and not _UNIT_AFTER.match(text[m.end():].lstrip()) \
                and not (_OP_BEFORE.search(text[:m.start()].rstrip())
                         and re.search(r"\d|plus|minus|times|divided|percent", text[:m.start()], re.I)):
            return m.group(0)
        return str(value)
    return _NUMBER_RUN.sub(swap, text)


def tidy(text: str) -> str:
    """Parakeet writes 'What's the weather?' — make it look like Google's output."""
    text = text.strip().rstrip(".?!")
    text = re.sub(r"\bper cent\b", "percent", text, flags=re.I)
    return words_to_digits(text)


# ──────────────────────────────────────────────────────────
# THE EAR
# ──────────────────────────────────────────────────────────
def _switch(mode: str, reason: str = ""):
    global _mode, _retry_at
    if mode == "offline":
        _retry_at = time.time() + GOOGLE_RETRY_AFTER
    if _mode == mode:
        return
    _mode = mode
    print(f"[Ear] {'Switched to OFFLINE ear' if mode == 'offline' else 'Online ear restored'}"
          f"{' — ' + reason if reason else ''}")
    if _on_mode:
        try: _on_mode(mode)
        except Exception as e: print(f"[Ear] mode callback error: {e}")


def recognize(recognizer: sr.Recognizer, audio: sr.AudioData) -> str | None:
    """Text for `audio`, or None if nothing could be made out."""
    if OFFLINE_EAR == "always":
        return _parakeet(audio)

    if _mode == "online" or time.time() >= _retry_at:
        try:
            text = recognizer.recognize_google(audio, language=LANGUAGE)
            _switch("online")
            return text
        except sr.UnknownValueError:
            _switch("online")              # Google answered — it just heard noise
            return None
        except Exception as e:             # no internet, timeout, service down…
            if OFFLINE_EAR == "off":
                raise
            _switch("offline", f"{type(e).__name__}: {e}"[:160])

    return _parakeet(audio)