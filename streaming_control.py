"""
streaming_control.py — Streaming responses + session memory for ORION MK2
──────────────────────────────────────────────────────────────────────────
Streams Ollama output word by word.
When a complete sentence is detected (via punctuation),
that sentence is immediately passed to speak() — so Orion
starts talking before the full response is finished.

SESSION MEMORY
──────────────
_history holds the running conversation as a list of
{"role": "user"|"assistant", "content": str} dicts.

Two ways context gets into history:

1. cmd_chat — automatically via stream_response()
    Every time Orion has a conversation the exchange is appended.

2. All other commands — via remember_exchange()
    Commands like cmd_weather_spoken, cmd_calendar_read etc. call
    remember_exchange(user_msg, assistant_response) after executing
    so follow-up questions have context:
    "What's the weather in Tokyo?" → remember_exchange called
    "Book a trip there" → Orion knows "there" = Tokyo

History is capped at MAX_HISTORY_TURNS pairs to avoid overflowing
the model's context window. Cleared on sleep via clear_history().

pip install ollama
──────────────────────────────────────────────────────────────────────────
"""

import re
import threading
from queue import Queue

import ollama

# ── Injected from main.py ─────────────────────────────────
_speak_fn         = None
_ui_transcript_fn = None

# ── Session history ───────────────────────────────────────
_history: list[dict] = []

# Max user/assistant pairs to keep in context
# 10 pairs = 20 messages — enough for rich context
MAX_HISTORY_TURNS = 10

# Sentence-ending punctuation
# Sentence end = . ! ? followed by a space. Requiring the space means
# decimals like "40.8" or "568.26" are never split ("40. 8"), and while
# streaming we wait for the next word before deciding a sentence ended.
_SENTENCE_END = re.compile(r'[.!?]+(?=\s)')

# Leaked "thinking" tags from newer models — never spoken or remembered
_THINK_TAG = re.compile(r"</?think>")

# How long the model stays in VRAM after the last request. Ollama's
# default is 5 minutes; after that the next command waits several
# seconds to reload. -1 = never unload, "0" = unload immediately.
KEEP_ALIVE = "10m"

# Newer models (Qwen3 / Qwen3.5 …) "think" silently before answering,
# which adds a delay to every reply — bad for a voice assistant.
# False turns that off. Models without a thinking mode are unaffected.
THINKING = False

_think_supported = True   # flips to False if this model/library rejects the option


def _ollama_chat(**kwargs):
    """
    ollama.chat() with thinking switched off where possible.
    Falls back silently if the model has no thinking mode, or the
    installed ollama library is too old to know the option.
    """
    global _think_supported
    if _think_supported:
        try:
            result = ollama.chat(think=THINKING, **kwargs)
            if kwargs.get("stream"):
                # A streamed reply only contacts Ollama when first read, so read
                # the first piece here — any "no thinking mode" error shows up now.
                first = next(result, None)
                return _chain(first, result)
            return result
        except TypeError:
            print("[AI] ollama library too old for 'think' — run: pip install -U ollama")
            _think_supported = False
        except Exception as e:
            if "think" not in str(e).lower():
                raise
            print(f"[AI] {kwargs.get('model')} has no thinking mode — fine, carrying on")
            _think_supported = False
    return ollama.chat(**kwargs)


def _chain(first, rest):
    if first is not None:
        yield first
    yield from rest


# ── Init ──────────────────────────────────────────────────

_should_stop_fn = None    # returns True when the user has cut Orion off


_prefetch_fn = None    # starts making a sentence's audio early (overlap)


def init(speak_fn, ui_transcript_fn, should_stop=None, prefetch_fn=None):
    """Call once from main.py after defining speak and ui_show_transcript."""
    global _speak_fn, _ui_transcript_fn, _should_stop_fn, _prefetch_fn
    _speak_fn         = speak_fn
    _ui_transcript_fn = ui_transcript_fn
    _should_stop_fn   = should_stop
    _prefetch_fn      = prefetch_fn


def _queue_sentence(q, sentence: str):
    """Queue a sentence to be spoken, and start making its audio straight away
    so it's ready by the time the sentence before it has finished."""
    if _prefetch_fn:
        try:
            _prefetch_fn(sentence)
        except Exception as e:
            print(f"[Stream] Prefetch error: {e}")
    q.put(sentence)


# ── History management ────────────────────────────────────

def clear_history():
    """
    Wipe the session history.
    Called when Orion goes to sleep so each active session starts fresh.
    """
    global _history
    _history = []
    print("[Memory] Session history cleared.")


def remember_exchange(user_msg: str, assistant_msg: str):
    """
    Manually add a user/assistant exchange to history.

    Called by non-chat commands (weather, calendar, timers etc.)
    after they execute, so follow-up questions have context.

    Example:
        cmd_weather_spoken fetches Tokyo weather and speaks it,
        then calls:
            remember_exchange(
                "What's the weather in Tokyo?",
                "Currently in Tokyo: partly cloudy, 18 degrees..."
            )
        Now if the user says "book a trip there", Orion knows
        "there" = Tokyo.
    """
    _append_history("user",      user_msg)
    _append_history("assistant", assistant_msg)


def _append_history(role: str, content: str):
    """Add a message and trim to MAX_HISTORY_TURNS pairs."""
    global _history
    _history.append({"role": role, "content": content})
    max_messages = MAX_HISTORY_TURNS * 2
    if len(_history) > max_messages:
        _history = _history[-max_messages:]


def _build_messages(system: str, user_prompt: str) -> list[dict]:
    """
    Assemble the full message list for ollama.chat():
      [system] + [history so far] + [current user message]
    """
    return (
        [{"role": "system", "content": system}]
        + list(_history)
        + [{"role": "user", "content": user_prompt}]
    )


# ── Sentence splitter ─────────────────────────────────────

def _split_sentences(buffer: str) -> tuple[list[str], str]:
    """
    Given a text buffer return (complete_sentences, leftover).
    Splits on . ! ? keeping punctuation with each sentence.
    """
    sentences = []
    last_end  = 0
    for match in _SENTENCE_END.finditer(buffer):
        end      = match.end()
        sentence = buffer[last_end:end].strip()
        if sentence:
            sentences.append(sentence)
        last_end = end
    leftover = buffer[last_end:].lstrip()   # keep trailing spaces, or words get glued together
    return sentences, leftover


# ── TTS worker ────────────────────────────────────────────

def _speak_worker(queue: Queue):
    """
    Dedicated thread — pulls sentences from the queue and speaks
    them one at a time so TTS never overlaps with streaming.
    """
    while True:
        sentence = queue.get()
        if sentence is None:    # poison pill
            queue.task_done()
            break
        try:
            if _speak_fn:
                _speak_fn(sentence)
        except Exception as e:
            print(f"[Stream] TTS error: {e}")
        finally:
            queue.task_done()


# ── Core: streaming chat with memory ─────────────────────

def stream_response(
    prompt:  str,
    system:  str,
    model:   str  = "qwen2.5:7b",
    show_ui: bool = True,
    max_sentences: int | None = None,
    remember_as: str | None = None,
) -> str:
    """
    Stream an Ollama response, speaking each sentence as it arrives.
    max_sentences: stop after this many sentences (always at a sentence
    end, so it sounds complete). Small models ignore "keep it short".
    Automatically appends the exchange to session history.

    Parameters
    ----------
    prompt   : the user message
    system   : the system prompt / persona
    model    : Ollama model name
    show_ui  : whether to update the transcript panel live
    remember_as : what to store in history as the user's message instead of
                  `prompt` (e.g. the question, not the pages of search results)

    Returns
    -------
    The full assembled response as a string.
    """
    speech_queue  = Queue()
    full_response = []
    spoken        = []          # the sentences actually said
    buffer        = ""
    kept_len      = 0           # how much of the text is complete sentences (line breaks kept)
    finished      = False       # the model finished on its own (not cut off)

    worker = threading.Thread(
        target=_speak_worker,
        args=(speech_queue,),
        daemon=True,
    )
    worker.start()

    try:
        messages = _build_messages(system, prompt)

        stream = _ollama_chat(
            model    = model,
            messages = messages,
            stream   = True,
            keep_alive = KEEP_ALIVE,
        )

        for chunk in stream:
            if _should_stop_fn and _should_stop_fn():
                buffer = ""                 # cut off — don't speak the rest
                break
            token = chunk["message"]["content"]
            if not token:
                continue

            buffer        += token
            full_response.append(token)

            if show_ui and _ui_transcript_fn:
                _ui_transcript_fn("".join(full_response))

            sentences, buffer = _split_sentences(buffer)
            kept_len = len("".join(full_response)) - len(buffer)
            for sentence in sentences:
                sentence = _THINK_TAG.sub("", sentence).strip()
                if sentence:
                    _queue_sentence(speech_queue, sentence)
                    spoken.append(sentence)
            if max_sentences and len(spoken) >= max_sentences:
                buffer = ""                 # enough said — stop generating
                break

        else:
            finished = True
        buffer = _THINK_TAG.sub("", buffer).strip()
        if buffer:
            _queue_sentence(speech_queue, buffer)
            spoken.append(buffer)

    except Exception as e:
        error_msg = f"I encountered a streaming error, sir: {e}"
        speech_queue.put(error_msg)
        if _ui_transcript_fn:
            _ui_transcript_fn(error_msg)
        print(f"[Stream] Error: {e}")

    finally:
        speech_queue.put(None)
        worker.join()

    # The reply as written — line breaks and lists intact — up to the last
    # complete sentence (or all of it if the model finished by itself)
    full = "".join(full_response)
    response_text = _THINK_TAG.sub("", full if finished else full[:kept_len]).strip()
    if spoken and not response_text:
        response_text = " ".join(spoken).strip()

    # Save exchange to history so the next call has context
    if response_text.strip():
        _append_history("user",      remember_as or prompt)
        _append_history("assistant", response_text)

    return response_text


# ── Function routing call (no memory) ────────────────────

def stream_function_call(
    user_input:  str,
    tool_schema: str,
    model:       str = "qwen2.5:7b",
    context:     str = "",
) -> str:
    """
    Non-streaming Ollama call for command routing.
    Doesn't use the chat history, but can be given a short `context`
    (the last exchange or two) so follow-ups like "what about tomorrow"
    or "make it 15" are routed correctly.
    Returns the raw JSON text (one or more JSON objects).
    """
    recent = (
        f"\n\nRecent conversation (for context only):\n{context}"
        if context else ""
    )
    try:
        response = _ollama_chat(
            model    = model,
            messages = [
                {
                    "role":    "user",
                    "content": (
                        tool_schema
                        + recent
                        + f'\n\nUser says now: "{user_input}"\n\n'
                        + "Respond with only JSON."
                    ),
                }
            ],
            stream = False,
            keep_alive = KEEP_ALIVE,
        )
        return response["message"]["content"].strip()
    except Exception as e:
        print(f"[Stream] Function call error: {e}")
        return ""

def quick_ask(prompt: str, model: str = "qwen2.5:7b") -> str:
    """One short, non-streamed answer (no chat history). '' on failure."""
    try:
        response = _ollama_chat(
            model=model, messages=[{"role": "user", "content": prompt}],
            stream=False, keep_alive=KEEP_ALIVE,
        )
        return response["message"]["content"].strip()
    except Exception as e:
        print(f"[Stream] quick_ask error: {e}")
        return ""