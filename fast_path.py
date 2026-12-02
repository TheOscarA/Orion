"""
ORION MK2 — fast_path.py
────────────────────────────────────────────────────────────
Instant routing for common, unambiguous commands.

Asking Qwen which function to call takes a moment on every
command. For simple phrases like "what's the time" or "pause"
there's only one sensible answer, so we match them here with
plain Python and skip the model entirely.

Each pattern must match the WHOLE phrase, so longer requests
still go to Qwen:
    "pause"              → fast path (cmd_pause_music)
    "pause and tell me…" → Qwen

To add a phrase: add a row to FAST_PATHS below.
    (regex, "cmd_name", function_that_builds_args_from_match)
────────────────────────────────────────────────────────────
"""

import re


def _no_args(_m):
    return {}

def _level(m):
    return {"level": int(m.group("n"))}


# Words people add around a command that don't change its meaning.
_PREFIX = re.compile(
    r"^(?:(?:hey |ok |okay )?orion[,]? |(?:can|could|would) you (?:please )?|please )+"
)
_SUFFIX = re.compile(r"(?: (?:please|sir|for me|thanks|thank you|orion))+$")

_TODO = r"(?:to-?do|to do)"

FAST_PATHS = [
    # ── Time & date ───────────────────────────────────────
    (r"what(?:'s| is) the time(?: now| right now)?|what time is it(?: now| right now)?|time",
     "cmd_time", _no_args),
    (r"what(?:'s| is) (?:the date|today's date)(?: today)?|what day is it(?: today)?|what(?:'s| is) today",
     "cmd_date", _no_args),

    # ── Weather (default city) ────────────────────────────
    (r"(?:what(?:'s| is)|how(?:'s| is)) the weather(?: like)?(?: today| outside| now| right now)?|weather",
     "cmd_weather_spoken", _no_args),

    # ── Music ─────────────────────────────────────────────
    (r"(?:play|resume|unpause)(?: the| some)?(?: music| song)?|continue (?:playing|the music)",
     "cmd_play_music", _no_args),
    (r"pause(?: it| the| this)?(?: music| song)?|stop the (?:music|song)",
     "cmd_pause_music", _no_args),
    (r"skip(?: it| this| the)?(?: song| track)?|(?:play )?(?:the )?next (?:song|track)",
     "cmd_skip_song", _no_args),
    (r"(?:play )?(?:the )?(?:previous|last) (?:song|track)|go back(?: a| one)?(?: song| track)?",
     "cmd_previous_song", _no_args),
    (r"restart (?:the|this) (?:song|track)|(?:play )?(?:this|the) song (?:again|from the (?:start|beginning))"
     r"|start (?:the|this) song (?:again|over)",
     "cmd_restart_song", _no_args),

    (r"what(?:'s| is) (?:this |the )?(?:song|track|playing)(?: called| right now| now)?"
     r"|what song is (?:this|playing)|who (?:sings|is singing) (?:this|it)|what am i listening to",
     "cmd_now_playing", _no_args),

    # ── Volume & brightness (need a number) ───────────────
    (r"(?:(?:set|turn|change|put) )?(?:the )?volume(?: up| down)?(?: to| at)? (?P<n>\d{1,3})(?: percent)?",
     "cmd_volume", _level),
    (r"(?:(?:set|turn|change|put) )?(?:the )?(?:screen )?brightness(?: up| down)?(?: to| at)? (?P<n>\d{1,3})(?: percent)?",
     "cmd_brightness", _level),

    # ── System ────────────────────────────────────────────
    (r"(?:take |grab )?(?:a )?screenshot",
     "cmd_screenshot", _no_args),
    (r"(?:run )?(?:system )?diagnostics|system (?:stats|status)|check (?:the )?system",
     "cmd_system_stats", _no_args),
    (r"show (?:me )?(?:all )?(?:my )?(?:the )?(?:open )?windows",
     "cmd_show_windows", _no_args),

    # ── Info ──────────────────────────────────────────────
    (r"(?:what(?:'s| is) )?(?:the )?(?:latest )?news|(?:read|tell) me the news|what(?:'s| is) in the news",
     "cmd_news", _no_args),
    (r"(?:open |show me |read )?(?:the |my )?daily text",
     "cmd_daily_text", _no_args),
    (rf"what(?:'s| is) on my {_TODO} list|(?:read|show)(?: me)? my {_TODO} list|what do i need to do(?: today)?",
     "cmd_todo_read", _no_args),
    (r"what(?:'s| is) on my calendar today|what(?:'s| is) my schedule today"
     r"|do i have anything (?:on )?today|what have i got (?:on )?today",
     "cmd_calendar_read", lambda m: {"day": "today"}),
    (r"what(?:'s| is) on my calendar|(?:read|show)(?: me)? my calendar"
     r"|what(?:'s| is) my schedule(?: like)?",
     "cmd_calendar_read", _no_args),
    (r"(?:list|what are|read)(?: me)? (?:my |the )?timers|how (?:long|much time) is left(?: on (?:my|the) timers?)?",
     "cmd_list_timers", _no_args),

    # ── Memory ────────────────────────────────────────────
    (r"(?:remember|don't forget|keep in mind|note) (?:that|this|it)",
     "cmd_remember", lambda m: {"fact": ""}),
    (r"(?:remember|don't forget|keep in mind|make a note) that (?P<f>.+)",
     "cmd_remember", lambda m: {"fact": m.group("f")}),
    (r"forget (?:that|it|this|what i (?:just )?said|the last (?:one|thing))",
     "cmd_forget", lambda m: {"thing": ""}),
    (r"what do you (?:know|remember) about me|what (?:have you|do you have) (?:remembered|saved)(?: about me)?"
     r"|(?:show|open) (?:me )?(?:your |my )?memor(?:y|ies)",
     "cmd_recall", _no_args),

    # ── Misc ──────────────────────────────────────────────
    (r"flip a coin|(?:do a )?coin (?:flip|toss)|heads or tails",
     "cmd_flip_coin", _no_args),
]

# ── Maths (exact, no model) ──
_NUM = r"(-?\d+(?:\.\d+)?)"
_OPS = {"plus": "+", "add": "+", "minus": "-", "take away": "-", "times": "*",
        "multiplied by": "*", "x": "*", "divided by": "/", "over": "/", "to the power of": "**"}
FAST_PATHS += [
    (rf"(?:what(?:'s| is)? )?{_NUM} ?(?:%|percent) of {_NUM}",
     "cmd_calculate", lambda m: {"expression": f"{m.group(1)}/100*{m.group(2)}"}),
    (rf"(?:what(?:'s| is)? )?{_NUM} ({'|'.join(sorted(map(re.escape, _OPS), key=len, reverse=True))}) {_NUM}",
     "cmd_calculate", lambda m: {"expression": f"{m.group(1)}{_OPS[m.group(2)]}{m.group(3)}"}),
    (rf"(?:what(?:'s| is)? )?the square root of {_NUM}",
     "cmd_calculate", lambda m: {"expression": f"{m.group(1)}**0.5"}),
]

_COMPILED = [(re.compile(rf"(?:{p})"), fn, build) for p, fn, build in FAST_PATHS]


import ast
import operator

_SAFE_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
             ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}

def calculate(expression: str) -> float:
    """Evaluate arithmetic safely (numbers and + - * / ** % only — no code)."""
    expr = str(expression).replace("^", "**").replace("×", "*").replace("÷", "/")
    expr = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", expr)      # "17%" -> (17/100)

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent too large")
            return _SAFE_OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_OPS:
            return _SAFE_OPS[type(node.op)](ev(node.operand))
        raise ValueError(f"not allowed: {ast.dump(node)[:40]}")
    return ev(ast.parse(expr, mode="eval"))

def format_number(x: float) -> str:
    """40.800000001 -> '40.8', 100.0 -> '100', 1234567 -> '1,234,567'"""
    if isinstance(x, float) and x.is_integer():
        x = int(x)
    if isinstance(x, int):
        return f"{x:,}"
    return f"{round(x, 4):,}".rstrip("0").rstrip(".")


def normalise(text: str) -> str:
    """Lowercase, tidy punctuation and strip filler like 'can you' / 'please'."""
    t = text.lower().strip()
    t = t.replace("’", "'").replace("%", " percent")
    t = re.sub(r"\b(what|that|how|where|who)s\b", r"\1's", t)   # "whats" -> "what's"
    t = re.sub(r"[?!.,]+$", "", t)        # trailing punctuation from Google
    t = re.sub(r"\s+", " ", t).strip()
    t = _PREFIX.sub("", t)
    t = _SUFFIX.sub("", t)
    return t.strip()


def match_fast_path(text: str) -> dict | None:
    """
    Return {"function": ..., "args": {...}} if the phrase is a known
    simple command, otherwise None (and the caller asks Qwen).
    """
    t = normalise(text)
    if not t:
        return None
    for pattern, fn_name, build_args in _COMPILED:
        m = pattern.fullmatch(t)
        if m:
            return {"function": fn_name, "args": build_args(m)}
    return None


# ──────────────────────────────────────────────────────────
# PHRASE MATCHING (wake / sleep libraries)
# ──────────────────────────────────────────────────────────
# Forgiving matching with Python's built-in difflib — no model, takes
# microseconds. Catches Google's near-misses like "wakie wakie".

from difflib import SequenceMatcher

def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))

def phrase_in(text: str, phrases, fuzzy: bool = True) -> str | None:
    """
    Return the phrase from `phrases` found in `text`, or None.
    Exact word match first; then (if fuzzy) a close match on any
    run of words the same length as the phrase.
    """
    words  = _words(text)
    joined = " " + " ".join(words) + " "
    for p in phrases:
        if " " + " ".join(_words(p)) + " " in joined:
            return p
    if not fuzzy:
        return None
    for p in phrases:
        pw = _words(p)
        n  = len(pw)
        target    = " ".join(pw)
        threshold = 0.85 if n == 1 else 0.8     # single words need a closer match
        for i in range(len(words) - n + 1):
            if SequenceMatcher(None, " ".join(words[i:i + n]), target).ratio() >= threshold:
                return p
    return None

_FILLER = {"orion", "ok", "okay", "please", "alright", "right", "thanks", "hey", "well", "so"}

def is_just(text: str, phrases, fuzzy: bool = False) -> str | None:
    """
    Like phrase_in, but only if the phrase is (almost) ALL that was said —
    so "I'm done" sends Orion to sleep, but "remind me when I'm done" doesn't.
    """
    p = phrase_in(text, phrases, fuzzy=fuzzy)
    if not p:
        return None
    extra = [w for w in _words(text) if w not in _FILLER and w not in _words(p)]
    return p if len(extra) <= 1 else None