"""
ORION MK2 — memory_control.py
────────────────────────────────────────────────────────────
Orion's long-term memory: things he keeps after sleeping and restarts.

Two plain-text files in the memory/ folder (edit them freely):

  profile.md — who sir is: name, family, likes, how he wants things done.
               Short. Given to Orion with EVERY chat reply.
  notes.md   — everything else ("the wifi password is on the router",
               "Mia's birthday party is at Nando's"). Can grow long. Only
               the notes that share words with what you just said are given
               to Orion, so they don't slow him down.

One memory per line, starting with "- ". Anything else (headings,
comments) is ignored and left alone.

How things get in:
  • "Remember that my sister is called Mia"     → saved straight away
  • You mention something personal in passing   → "Shall I remember that, sir?"
  • You edit the files yourself
How things get out:
  • "Forget that" (the last thing saved) / "forget my sister's name"
  • The ✕ next to it in the Memory widget
  • Delete the line from the file
────────────────────────────────────────────────────────────
"""

import re
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock

# ──────────────────────────────────────────────────────────
# SETTINGS
# ──────────────────────────────────────────────────────────
MEMORY_DIR    = Path(__file__).resolve().parent.parent / "memory"
PROFILE_FILE  = MEMORY_DIR / "profile.md"
NOTES_FILE    = MEMORY_DIR / "notes.md"
PROFILE_LIMIT = 25      # profile lines — beyond this, new facts go to notes
NOTES_PER_REPLY = 3     # most notes given to Orion with one reply

_PROFILE_HEADER = """# Orion — profile
# Who sir is. Orion sees this with every chat reply, so keep it short.
# One fact per line, starting with "- ". Lines starting with # are ignored.

- Sir's name is Oscar.
"""
_NOTES_HEADER = """# Orion — notes
# Things Orion has been asked to remember. He's only reminded of the ones
# that relate to what you're talking about. One per line, starting with "- ".

"""

_lock = Lock()
_last_saved: tuple[Path, str] | None = None     # for "forget that"

_STOPWORDS = set("""
a an the and or but if of to in on at by for with about from into over is are was
were be been am i me my mine you your he his she her it its we our they their them
this that these those what when where who which how why do does did done have has
had can could will would should shall may might must not no yes so just very really
than then there here up down out off again also too some any all more most other
sir orion please thanks thank okay ok yeah well like get got going gonna want know
tell say said one thing things something
""".split())


# ──────────────────────────────────────────────────────────
# FILES
# ──────────────────────────────────────────────────────────
def init():
    MEMORY_DIR.mkdir(exist_ok=True)
    if not PROFILE_FILE.exists():
        PROFILE_FILE.write_text(_PROFILE_HEADER, encoding="utf-8")
    if not NOTES_FILE.exists():
        NOTES_FILE.write_text(_NOTES_HEADER, encoding="utf-8")


def _read(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []


def _items(path: Path) -> list[str]:
    """The memories in a file (lines starting with '- '), without the dash."""
    return [l[2:].strip() for l in _read(path) if l.startswith("- ") and l[2:].strip()]


def _note_text(item: str) -> str:
    """Notes carry the date they were saved: '[2026-11-30] text' -> 'text'."""
    return re.sub(r"^\[\d{4}-\d{2}-\d{2}\]\s*", "", item)


# ──────────────────────────────────────────────────────────
# READING (for Orion's prompt and the UI)
# ──────────────────────────────────────────────────────────
def _keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))
    out = set()
    for w in words:
        w = w.removesuffix("'s")
        if len(w) < 3 or w in _STOPWORDS:
            continue
        out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)   # "sisters" ~ "sister"
    return out


def relevant_notes(message: str, limit: int = NOTES_PER_REPLY) -> list[str]:
    """Notes that share words with `message`, best match first."""
    want = _keywords(message)
    if not want:
        return []
    scored = []
    for item in _items(NOTES_FILE):
        text  = _note_text(item)
        score = len(want & _keywords(text))
        if score:
            scored.append((score, text))
    scored.sort(key=lambda s: -s[0])
    return [t for _, t in scored[:limit]]


def prompt_block(message: str = "", everything: bool = False) -> str:
    """The memory section added to Orion's chat prompt."""
    profile = _items(PROFILE_FILE)
    notes   = [_note_text(n) for n in _items(NOTES_FILE)] if everything \
              else relevant_notes(message)
    if not profile and not notes:
        return ""
    lines = ["\n\nYOUR LONG-TERM MEMORY of sir — the ONLY things you know about him. "
             "Use them naturally when relevant; don't recite them unprompted. Never "
             "invent other memories or habits of his:"]
    lines += [f"- {p}" for p in profile]
    if notes:
        lines.append("Notes that may relate to this:" if not everything else "Notes:")
        lines += [f"- {n}" for n in notes]
    return "\n".join(lines)


def all_memories() -> list[dict]:
    """Everything, for the Memory widget."""
    return ([{"kind": "profile", "text": t} for t in _items(PROFILE_FILE)]
            + [{"kind": "note", "text": _note_text(t)} for t in _items(NOTES_FILE)])


def count() -> int:
    return len(_items(PROFILE_FILE)) + len(_items(NOTES_FILE))


# ──────────────────────────────────────────────────────────
# SAVING
# ──────────────────────────────────────────────────────────
def _similar(a: str, b: str) -> bool:
    a, b = a.lower().strip(" ."), b.lower().strip(" .")
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.85


def already_known(fact: str) -> bool:
    """Same wording, or (nearly) all the same key words as something saved."""
    want = _keywords(fact)
    for m in _items(PROFILE_FILE) + _items(NOTES_FILE):
        text = _note_text(m)
        if _similar(fact, text):
            return True
        if len(want) >= 2 and len(want & _keywords(text)) / len(want) >= 0.8:
            return True
    return False


def add(fact: str, kind: str = "note") -> str:
    """
    Save a fact. kind = "profile" or "note".
    Returns "saved", "known" (already there) or "empty".
    """
    global _last_saved
    fact = re.sub(r"\s+", " ", fact).strip().rstrip(".") + "."
    if len(fact) < 4:
        return "empty"
    fact = fact[0].upper() + fact[1:]
    with _lock:
        init()
        if already_known(fact):
            return "known"
        if kind == "profile" and len(_items(PROFILE_FILE)) >= PROFILE_LIMIT:
            kind = "note"                                # profile's full
        path = PROFILE_FILE if kind == "profile" else NOTES_FILE
        line = fact if kind == "profile" else f"[{date.today().isoformat()}] {fact}"
        text = path.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            text += "\n"
        path.write_text(text + f"- {line}\n", encoding="utf-8")
        _last_saved = (path, line)
    print(f"[Memory] Saved to {path.name}: {fact}")
    return "saved"


# ──────────────────────────────────────────────────────────
# FORGETTING
# ──────────────────────────────────────────────────────────
def _remove_line(path: Path, item: str) -> bool:
    lines = _read(path)
    for i, l in enumerate(lines):
        if l.startswith("- ") and l[2:].strip() == item:
            del lines[i]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True
    return False


def remove_exact(text: str) -> bool:
    """Delete the memory with exactly this text (used by the widget's ✕)."""
    with _lock:
        for path in (PROFILE_FILE, NOTES_FILE):
            for item in _items(path):
                if _note_text(item) == text:
                    print(f"[Memory] Forgot: {text}")
                    return _remove_line(path, item)
    return False


def forget(thing: str = "") -> str | None:
    """
    Forget the closest match to `thing`, or the last thing saved if `thing`
    is empty / "that" / "it". Returns what was forgotten, or None.
    """
    global _last_saved
    with _lock:
        if not thing.strip() or re.fullmatch(r"(?:that|it|this|the last (?:one|thing))\W*",
                                             thing.strip(), re.I):
            if _last_saved and _remove_line(*_last_saved):
                path, item = _last_saved
                _last_saved = None
                print(f"[Memory] Forgot: {_note_text(item)}")
                return _note_text(item)
            return None

        want, best, best_score = _keywords(thing), None, 0.0
        for path in (PROFILE_FILE, NOTES_FILE):
            for item in _items(path):
                text  = _note_text(item)
                have  = _keywords(text)
                score = len(want & have) / max(1, len(want)) if want else 0
                score = max(score, SequenceMatcher(None, thing.lower(), text.lower()).ratio())
                if score > best_score:
                    best, best_score = (path, item), score
        if best and best_score >= 0.5:
            _remove_line(*best)
            print(f"[Memory] Forgot: {_note_text(best[1])}")
            return _note_text(best[1])
        return None


# ──────────────────────────────────────────────────────────
# NOTICING THINGS WORTH REMEMBERING
# ──────────────────────────────────────────────────────────
# Statements about sir's life ("my sister's called Mia", "I'm allergic to
# nuts", "I support Villa") — Orion offers to remember these. Questions and
# commands don't count.
_PERSONAL = re.compile(
    r"\bmy (?:name|birthday|favou?rite|sister|brother|mum|mom|dad|mother|father|"
    r"girlfriend|boyfriend|wife|husband|partner|son|daughter|cousin|nan|gran|grandma|"
    r"grandad|grandpa|uncle|auntie|aunt|friend|best friend|mate|dog|cat|pet|car|team|"
    r"job|school|college|uni|university|course|exam|address)\b"
    r"|\bi(?:'m| am) (?:allergic|vegetarian|vegan|from|studying|learning|training|"
    r"working on|into|left[- ]handed|right[- ]handed|a (?:student|fan|big fan))\b"
    r"|\bi (?:really )?(?:like|love|hate|prefer|support|play|work|study|live|don't like|"
    r"can't stand|always|never|usually|drive|own|have a|have an)\b"
    r"(?!\s+(?:this|that|it|these|those|the way|how|what|when|you)\b)"
    r"|\bcall me\b",
    re.I)
_QUESTION = re.compile(
    r"^(?:\w+,? )?(?:what|who|where|when|why|how|which|can|could|would|will|do|does|did|"
    r"is|are|should|shall|have|has|tell me|set|play|open|turn|add|put|remind|make)\b", re.I)


def worth_offering(message: str) -> bool:
    """Is this a personal fact Orion should offer to remember?"""
    m = message.strip()
    if len(m.split()) < 3 or m.endswith("?") or _QUESTION.match(m):
        return False
    if re.search(r"\b(?:remember|forget|password|pin)\b", m, re.I):
        return False                       # handled elsewhere / never offer secrets
    if re.search(r"\b(?:today|tonight|right now|at the moment|this morning)\b", m, re.I):
        return False                       # passing moods, not facts
    return bool(_PERSONAL.search(m))


# ──────────────────────────────────────────────────────────
# TURNING WHAT SIR SAID INTO A FACT
# ──────────────────────────────────────────────────────────
_PROFILE_HINT = re.compile(
    r"name|call me|birthday|favou?rite|like|love|hate|prefer|allergic|vegetarian|vegan|"
    r"sister|brother|mum|mom|dad|mother|father|girlfriend|boyfriend|wife|husband|partner|"
    r"son|daughter|support|team|from|live|work|study|school|college|uni", re.I)


def simple_fact(said: str) -> tuple[str, str]:
    """Fallback without the model: 'my sister is Mia' -> ('Sir said: "my sister is Mia"', …).
    His own words in quotes — clear to Orion, and no mangled grammar."""
    fact = said.strip()
    fact = re.sub(r"^(?:(?:can you |please |orion,? )*(?:remember|note|keep in mind|"
                  r"don't forget)(?: that)?\s*)", "", fact, flags=re.I).strip(" .")
    if re.search(r"\b(?:i|i'm|i've|my|me|mine)\b", fact, re.I):
        fact = f'Sir said: "{fact}"'
    kind = "profile" if _PROFILE_HINT.search(said) and len(fact.split()) <= 14 else "note"
    return fact, kind


def make_fact(said: str, ask_model=None) -> tuple[str, str]:
    """
    Turn sir's words into (fact, kind). Uses the model if `ask_model` is given
    (a function prompt -> reply), falling back to simple pronoun swaps.
    """
    if ask_model:
        reply = ask_model(
            f'Sir (the user) said: "{said}"\n'
            "Rewrite the thing he wants remembered as ONE short fact about him, in the "
            "third person, calling him 'Sir' — e.g. \"Sir's sister is called Mia.\" or "
            "\"Sir likes his coffee black.\" Keep names and details exactly. "
            "On the next line write PROFILE if it's a lasting fact about who he is, his "
            "people or his preferences, or NOTE for anything else (plans, where things "
            "are, one-off details). Output only those two lines.")
        lines = [l.strip().strip('"') for l in (reply or "").splitlines() if l.strip()]
        if lines and 3 <= len(lines[0].split()) <= 30:
            kind = "profile" if len(lines) > 1 and "PROFILE" in lines[1].upper() else "note"
            return lines[0], kind
    return simple_fact(said)