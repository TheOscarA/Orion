"""
ORION MK2 — voice_control.py
────────────────────────────────────────────────────────────
Turns text into speech audio files.

  • Main voice: Edge TTS (en-GB-RyanNeural, online).
  • Backup voice: Piper (offline). If Edge fails — a 403, no internet,
    a timeout — Orion switches to the backup voice, says so once, and
    retries Edge every few minutes, announcing when it's back.
  • Overlap: prefetch() starts making a sentence's audio as soon as it
    exists, so it's usually ready before the previous sentence ends
    (no more ~1 s gaps between sentences).
  • Timing: every line prints how long it took, e.g. "[TTS] Edge 0.52s".

Audio files live in ~/.orion_voices/speech (outside OneDrive, which locks
files while syncing) and are deleted after they're played. The Piper
voice downloads once (~60 MB) into ~/.orion_voices.
────────────────────────────────────────────────────────────
"""

import asyncio
import os
import re
import time
import urllib.request
import uuid
import wave
from pathlib import Path
from threading import Lock, Thread

import edge_tts

# ──────────────────────────────────────────────────────────
# SETTINGS
# ──────────────────────────────────────────────────────────
MAIN_VOICE = "edge"            # "edge" (online) or "piper" (offline, faster)
EDGE_VOICE = "en-GB-RyanNeural"

# Backup voice: Piper "Prudence" (semaine speaker 0), 8% faster.
BACKUP_VOICE = {"file": "en_GB-semaine-medium", "path": "semaine/medium",
                "speaker": 0, "length_scale": 1 / 1.08}
# If MAIN_VOICE is ever switched to "piper", the shortlisted male voice was
# {"file": "en_GB-northern_english_male-medium",
#  "path": "northern_english_male/medium", "speaker": None, "length_scale": 1.0}
MAIN_PIPER_VOICE = BACKUP_VOICE

EDGE_TIMEOUT     = 8      # seconds before an Edge request counts as failed
EDGE_RETRY_AFTER = 180    # seconds on backup before trying Edge again

BACKUP_ANNOUNCEMENT  = "Online voice unavailable, sir. Switching to backup."
RESTORE_ANNOUNCEMENT = "Online voice restored, sir."

VOICE_DIR  = Path.home() / ".orion_voices"
SPEECH_DIR = VOICE_DIR / "speech"
_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_GB"

# ──────────────────────────────────────────────────────────
# STATE
# ──────────────────────────────────────────────────────────
_loop        = None          # Orion's TTS event loop
_clean       = lambda t: t   # text clean-up for speech (set by init)
_on_mode     = None          # callback(mode) — "edge" or "backup"
_piper       = {}            # voice file -> loaded PiperVoice
_piper_lock  = Lock()
_mode        = "edge"
_retry_at    = 0.0
_announce    = None          # announcement waiting to be spoken
_mode_lock   = Lock()
_prefetched  = {}            # text -> [concurrent future, …]
_pref_lock   = Lock()


def init(loop, clean_fn=None, on_mode_change=None):
    """Call once at startup with Orion's TTS loop."""
    global _loop, _clean, _on_mode
    _loop    = loop
    _clean   = clean_fn or _clean
    _on_mode = on_mode_change
    SPEECH_DIR.mkdir(parents=True, exist_ok=True)
    for old in SPEECH_DIR.glob("*"):              # leftovers from a crash
        try: old.unlink()
        except OSError: pass
    # Get the Piper voice ready in the background, so it's there the moment
    # Edge fails (downloading needs the internet, so do it while we have it)
    voices = [BACKUP_VOICE] + ([MAIN_PIPER_VOICE] if MAIN_VOICE == "piper" else [])
    Thread(target=lambda: [_load_piper(v) for v in voices], daemon=True).start()


def current_mode() -> str:
    return "backup" if (MAIN_VOICE == "edge" and _mode == "backup") else "edge"


# ──────────────────────────────────────────────────────────
# PIPER
# ──────────────────────────────────────────────────────────
def _load_piper(v: dict):
    with _piper_lock:
        if v["file"] in _piper:
            return _piper[v["file"]]
        try:
            from piper import PiperVoice
        except ImportError:
            print("[TTS] Backup voice needs: pip install piper-tts")
            return None
        try:
            VOICE_DIR.mkdir(parents=True, exist_ok=True)
            for suffix in (".onnx", ".onnx.json"):
                dest = VOICE_DIR / f"{v['file']}{suffix}"
                if dest.exists() and dest.stat().st_size > 1000:
                    continue
                print(f"[TTS] Downloading backup voice {dest.name} …")
                part = dest.with_name(dest.name + ".part")
                urllib.request.urlretrieve(f"{_HF}/{v['path']}/{v['file']}{suffix}", part)
                os.replace(part, dest)
            voice = PiperVoice.load(str(VOICE_DIR / f"{v['file']}.onnx"))
            _piper[v["file"]] = voice
            print("[TTS] Backup voice ready.")
            return voice
        except Exception as e:
            print(f"[TTS] Backup voice unavailable: {type(e).__name__}: {e}")
            return None


def _piper_synth(text: str, v: dict, path: Path):
    from piper import SynthesisConfig
    voice = _load_piper(v)
    if voice is None:
        raise RuntimeError("Piper voice not available")
    cfg = SynthesisConfig(speaker_id=v["speaker"], length_scale=v["length_scale"])
    with wave.open(str(path), "wb") as wf:
        voice.synthesize_wav(text, wf, syn_config=cfg)


def make_backup_clip(text: str, path) -> bool:
    """Save `text` in the backup voice to `path` (a .wav). Used for the quick
    replies ("One moment, sir") so they match the voice in backup mode."""
    path = Path(path)
    tmp  = path.with_name(path.stem + ".part.wav")
    try:
        _piper_synth(_clean(text), BACKUP_VOICE, tmp)
        os.replace(tmp, path)
        return True
    except Exception as e:
        print(f"[TTS] Couldn't make backup clip {text!r}: {e}")
        try: tmp.unlink()
        except OSError: pass
        return False


# ──────────────────────────────────────────────────────────
# MAKING AUDIO
# ──────────────────────────────────────────────────────────
def _new_path(ext: str) -> Path:
    return SPEECH_DIR / f"{uuid.uuid4().hex}{ext}"


async def _edge(text: str, timeout: float) -> Path:
    path = _new_path(".mp3")
    await asyncio.wait_for(edge_tts.Communicate(text, EDGE_VOICE).save(str(path)), timeout)
    if not path.exists() or path.stat().st_size < 500:
        raise RuntimeError("Edge returned no audio")
    return path


async def _piper_file(text: str, v: dict) -> Path:
    path = _new_path(".wav")
    await asyncio.to_thread(_piper_synth, text, v, path)
    return path


def _switch(mode: str, reason: str = ""):
    """Change between Edge and backup (once), and queue the announcement."""
    global _mode, _retry_at, _announce
    with _mode_lock:
        if mode == "backup":
            _retry_at = time.time() + EDGE_RETRY_AFTER
        if _mode == mode:
            return
        _mode = mode
        _announce = BACKUP_ANNOUNCEMENT if mode == "backup" else RESTORE_ANNOUNCEMENT
    print(f"[TTS] {'Switched to BACKUP voice' if mode == 'backup' else 'Online voice restored'}"
          f"{' — ' + reason if reason else ''}")
    if _on_mode:
        try: _on_mode(mode)
        except Exception: pass


async def synthesize(text: str) -> Path | None:
    """Make an audio file for `text`, using Edge or the backup voice."""
    spoken = _clean(text)
    start  = time.perf_counter()
    if not re.search(r"[^\W_]", spoken):
        return None                         # just "…" or "—" — nothing to say

    if MAIN_VOICE == "piper":
        path = await _piper_file(spoken, MAIN_PIPER_VOICE)
        print(f"[TTS] Piper {time.perf_counter() - start:.2f}s")
        return path

    if _mode == "edge" or time.time() >= _retry_at:
        trying_again = _mode == "backup"
        try:
            path = await _edge(spoken, EDGE_TIMEOUT if not trying_again else 4)
            print(f"[TTS] Edge {time.perf_counter() - start:.2f}s")
            if trying_again:
                _switch("edge")
            return path
        except Exception as e:
            if type(e).__name__ == "NoAudioReceived" and not trying_again:
                # Edge choked on this one sentence (odd symbols etc.) but it's still
                # online — say just this sentence in the backup voice, stay on Edge.
                print(f"[TTS] Edge had no audio for {spoken[:40]!r} — backup voice for this one")
            else:
                _switch("backup", f"{type(e).__name__}: {e}"[:160])

    try:
        start = time.perf_counter()                      # time Piper on its own
        path = await _piper_file(spoken, BACKUP_VOICE)
        print(f"[TTS] Piper (backup) {time.perf_counter() - start:.2f}s")
        return path
    except Exception as e:
        print(f"[TTS] No voice available — {type(e).__name__}: {e}")
        return None


def take_announcement() -> str | None:
    """The 'switching to backup / restored' line, if one is waiting."""
    global _announce
    with _mode_lock:
        a, _announce = _announce, None
    return a


# ──────────────────────────────────────────────────────────
# OVERLAP
# ──────────────────────────────────────────────────────────
def prefetch(text: str):
    """Start making `text`'s audio now, ready for when it's spoken."""
    if not text or not text.strip() or _loop is None:
        return
    fut = asyncio.run_coroutine_threadsafe(synthesize(text), _loop)
    with _pref_lock:
        _prefetched.setdefault(text, []).append(fut)


async def audio_for(text: str) -> Path | None:
    """The audio for `text`: prefetched if it was, otherwise made now."""
    with _pref_lock:
        queue = _prefetched.get(text)
        fut = queue.pop(0) if queue else None
        if queue == []:
            _prefetched.pop(text, None)
    if fut is not None:
        return await asyncio.wrap_future(fut)
    return await synthesize(text)


def discard_prefetched():
    """Throw away audio made for sentences that won't be spoken (e.g. after stop)."""
    with _pref_lock:
        futs = [f for q in _prefetched.values() for f in q]
        _prefetched.clear()
    for f in futs:
        f.add_done_callback(lambda done: _remove(done.result()) if not done.cancelled()
                            and done.exception() is None else None)


def _remove(path):
    try:
        if path:
            Path(path).unlink()
    except OSError:
        pass


def finished_with(path: Path | None):
    """Delete an audio file once it has been played."""
    _remove(path)