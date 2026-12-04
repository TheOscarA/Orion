"""
ORION MK2 — brain.py
────────────────────────────────────────────────────────────
Turns what you said into actions:

  1. A skill's "before" hook may answer it (e.g. "yes" to "Shall I remember that?")
  2. Fast path: a skill's exact phrase → run it, no model (instant)
  3. Otherwise the router model picks the skill(s) — up to 3 per request
  4. Guards drop anything you didn't actually ask for
  5. Each call runs; if nothing fits, Orion just chats

Everything goes through dispatch(text) — voice now, typed chat and the
phone later — so they all behave the same.
────────────────────────────────────────────────────────────
"""

import inspect
import json
import re
import time
from threading import Lock

import helpers.presence as presence
import skill_system
from orion import (request, router_context, stop_event, say, play_sound, reply_text,
                   ui_set_status, AI_MODEL, OTHER_PARTS_DONE_NOTE)
from helpers.streaming_control import stream_function_call

MAX_CALLS_PER_REQUEST = 3   # safety cap on "do X and Y and Z"

_one_at_a_time = Lock()     # spoken and typed requests take turns


# ──────────────────────────────────────────────────────────
# ROUTER
# ──────────────────────────────────────────────────────────
def router_context_text() -> str:
    return "\n".join(f'User: "{u}"\nOrion: "{o}"' for u, o in router_context)


def parse_calls(raw: str) -> list[dict]:
    """
    Read one or more JSON function calls from the model's reply.
    Accepts one object, several objects (one per line), or a JSON list.
    Unknown functions are dropped.
    """
    # Some models leak their "thinking" even with it switched off, e.g.
    #   {"function": "cmd_chat", …}  </think>  {"function": "cmd_time", …}  Wait, no…
    # Drop whole <think>…</think> blocks; at a stray tag, keep only the side
    # that has JSON (the part before it, if any) so rambling can't add commands.
    raw = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL)
    if "</think>" in raw or "<think>" in raw:
        before, _, after = re.split(r"(</?think>)", raw, maxsplit=1)
        raw = before if "{" in before else after
    raw = "\n".join(l for l in raw.splitlines() if not l.strip().startswith("```"))
    decoder, i, found = json.JSONDecoder(), 0, []
    while i < len(raw):
        if raw[i] in " \t\r\n,":
            i += 1
            continue
        try:
            obj, i = decoder.raw_decode(raw, i)
        except json.JSONDecodeError:
            break                                  # trailing junk — keep what we have
        found.extend(obj if isinstance(obj, list) else [obj])

    calls = []
    for c in found:
        if isinstance(c, dict):
            name = c.get("function")
            if isinstance(name, str) and skill_system.get(name) is None \
                    and skill_system.get("cmd_" + name) is not None:
                c["function"] = "cmd_" + name      # some models drop the prefix: "open_app"
        if not isinstance(c, dict) or skill_system.get(c.get("function")) is None:
            print(f"[AI] Ignoring invalid call: {c!r}")
            name = c.get("function") if isinstance(c, dict) else None
            if isinstance(name, str) and name.startswith("cmd_") and request.wish is not None:
                request.wish.append(name)          # it wanted a skill that doesn't exist yet
            continue
        args = c.get("args") if isinstance(c.get("args"), dict) else {}
        calls.append({"function": c["function"], "args": args})
    return calls[:MAX_CALLS_PER_REQUEST]


def ask_router(user_input: str) -> list[dict]:
    """Ask the model which skill(s) to run. [] means it couldn't work it out."""
    context = router_context_text()
    raw = stream_function_call(user_input, skill_system.router_prompt(user_input, context),
                               model=AI_MODEL, context=context)
    calls = parse_calls(raw) if raw else []
    if not calls:
        print(f"[AI] Couldn't read a command from: {raw[:200]!r}")
    return calls


# These open a page on the laptop's screen. From the phone you can't see that,
# so they search and answer in text instead.
SCREEN_ONLY_SEARCHES = {"cmd_search_google", "cmd_search_youtube", "cmd_search_wikipedia"}


def vet_calls(calls: list[dict], user_input: str) -> list[dict]:
    """Drop unasked-for commands (each skill's guards), duplicates and extra chats."""
    said, kept, seen, chatted = user_input.lower(), [], set(), False
    for c in calls:
        verdict = skill_system.vet(c["function"], dict(c.get("args") or {}), said)
        if verdict is None:
            continue
        fn, args = verdict
        if (request.source == "phone" and fn in SCREEN_ONLY_SEARCHES
                and skill_system.get("cmd_web_search")):
            print(f"[Dispatch] {fn} opens on the laptop screen — answering on the phone instead")
            # your own words make the better query ("any FREE options in the friendslop genre")
            query = user_input if len(user_input.split()) <= 20 else (args.get("query") or user_input)
            fn, args = "cmd_web_search", {"query": query}
        if fn == "cmd_chat":
            if chatted:
                continue                      # one chat reply per request
            chatted = True
        key = (fn, json.dumps(args, sort_keys=True))
        if key in seen:
            continue                          # exact duplicate
        seen.add(key)
        kept.append({"function": fn, "args": args})
    return kept


def words_from_user(message: str, user_input: str) -> bool:
    """True if a chat message is mostly the user's own words (not the model's answer)."""
    said  = set(re.findall(r"[a-z']+", user_input.lower()))
    words = re.findall(r"[a-z']+", str(message).lower())
    return bool(words) and sum(w in said for w in words) / len(words) >= 0.6


def warm_up():
    """
    One throwaway routing request at startup. This loads the model into
    VRAM (it then stays loaded — see KEEP_ALIVE in streaming_control)
    so your first real command doesn't wait for the model to load.
    """
    start = time.time()
    try:
        stream_function_call("what time is it", skill_system.full_prompt(), model=AI_MODEL)
        print(f"[AI] Model warmed up in {time.time() - start:.1f}s")
    except Exception as e:
        print(f"[AI] Warm-up failed (Orion will still work): {e}")


# ──────────────────────────────────────────────────────────
# DISPATCH
# ──────────────────────────────────────────────────────────
def dispatch(user_input: str, typed: bool = False, source: str = "") -> str:
    """
    Work out what `user_input` asks for and do it.
    typed=True (chat mode, phone): Orion replies in text and stays quiet.
    source: "voice", "chat" or "phone" — skills can check request.source
    (e.g. a screenshot asked for from the phone gets sent to the phone).
    Returns everything Orion said, as one message.
    """
    with _one_at_a_time:
        request.parts = []
        request.source = source or ("chat" if typed else "voice")
        print(f"[Dispatch] {'Typed' if typed else 'Input'}: {user_input!r}")
        ui_set_status("understanding")
        request.quiet = typed

        # If routing + the command take a moment, Orion says "One moment, sir."
        # Quick commands speak before the delay, which cancels it automatically.
        if not typed:
            presence.schedule_ack()
        try:
            _run_dispatch(user_input)
        finally:
            presence.cancel_ack()   # silent commands (pause, volume) never get an ack
            request.quiet = False
            reply, request.parts = reply_text(), None
        return reply

def busy() -> bool:
    """Is a request being handled right now?"""
    return _one_at_a_time.locked()


def _run_dispatch(user_input: str):
    request.routing_failed = False
    request.chat_note      = ""
    request.user_input     = user_input
    request.reply_log      = []
    request.wish           = []
    stop_event.clear()
    calls = []

    try:
        # A skill may want to answer this itself ("yes" to "Shall I remember that?")
        for hook in skill_system.hooks("before"):
            try:
                if hook(user_input):
                    return
            except Exception as e:
                print(f"[Skills] before-hook {hook.__name__} failed: {e}")

        # Simple, unambiguous phrases skip the model entirely
        call = skill_system.match_fast(user_input)
        if call:
            print("[Dispatch] Fast path")
            calls = [call]
        else:
            calls = vet_calls(ask_router(user_input), user_input)
            if not calls:
                request.routing_failed = True
                calls = [{"function": "cmd_chat", "args": {"message": user_input}}]

        for call in calls:
            fn_name = call["function"]
            args    = call.get("args", {})

            # The router sometimes writes its OWN answer into the chat message
            # instead of passing on what you said. Use your exact words unless
            # it's one part of a multi-step request ("…and tell me a joke").
            if fn_name == "cmd_chat":
                msg = args.get("message", "")
                if len(calls) == 1 or not words_from_user(msg, user_input):
                    msg = user_input
                if len(calls) > 1:
                    request.chat_note = OTHER_PARTS_DONE_NOTE
                args = {"message": msg}

            if stop_event.is_set():
                print("[Dispatch] Stopped — skipping the rest")
                break
            print(f"[Dispatch] -> {fn_name}({args})")
            run_one(fn_name, args, user_input)

        for hook in skill_system.hooks("after"):
            try:
                hook(user_input, calls)
            except Exception as e:
                print(f"[Skills] after-hook {hook.__name__} failed: {e}")
    finally:
        stop_event.clear()
        reply = " ".join(request.reply_log or [])
        router_context.append((user_input, reply[:300] or "(done, nothing said)"))
        request.reply_log = None


_OFFLINE_ERRORS = re.compile(
    r"unable to find the server|getaddrinfo|name resolution|connection|timed out|"
    r"network is unreachable|no route to host|max retries", re.I)


def _looks_offline(e: Exception) -> bool:
    return bool(_OFFLINE_ERRORS.search(f"{type(e).__name__} {e}"))


def _chat(message: str):
    s = skill_system.get("cmd_chat")
    if s:
        s.fn(message)
    else:
        say("My conversation skill isn't loaded, sir. Check skills/chat.py.")


def run_one(fn_name: str, args: dict, user_input: str):
    """Run one skill, coping with bad arguments and errors."""
    s = skill_system.get(fn_name)
    if s is None:
        request.routing_failed = True
        return _chat(user_input)
    fn = s.fn
    # Drop options the skill doesn't have (models sometimes invent them,
    # e.g. cmd_list_timers(label="pasta")) instead of failing outright.
    params = inspect.signature(fn).parameters
    if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
        extra = [k for k in args if k not in params]
        if extra:
            print(f"[Dispatch] Ignoring unknown option(s) for {fn_name}: {extra}")
            args = {k: v for k, v in args.items() if k in params}
    try:
        fn(**args) if args else fn()
    except TypeError as e:
        print(f"[Dispatch] Argument error for {fn_name}: {e}")
        request.routing_failed = True
        _chat(user_input)
    except Exception as e:
        print(f"[Dispatch] Unexpected error in {fn_name} ({s.file}): {type(e).__name__}: {e}")
        play_sound("error")
        if _looks_offline(e):
            say("I can't reach that without the internet, sir.")
        else:
            say("I ran into an issue with that, sir. Please try again.")