"""
ORION MK2 — fast_path.py
────────────────────────────────────────────────────────────
Helpers for instant, no-model matching.

The phrases themselves now live with their skills — each skill's
`fast=[...]` in the skills/ folder (see skill_system.match_fast).
This file keeps the shared pieces:

  normalise(text)       lowercase, tidy punctuation, strip "can you" / "please"
  calculate / format_number   safe exact arithmetic
  phrase_in / is_just   forgiving phrase matching (wake / sleep words)
────────────────────────────────────────────────────────────
"""

import re


# Words people add around a command that don't change its meaning.
_PREFIX = re.compile(
    r"^(?:(?:hey |ok |okay )?orion[,]? |(?:can|could|would) you (?:please )?|please )+"
)
_SUFFIX = re.compile(r"(?: (?:please|sir|for me|thanks|thank you|orion))+$")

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