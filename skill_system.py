"""
ORION MK2 — skill_system.py
────────────────────────────────────────────────────────────
Loads Orion's skills from the skills/ folder.

Every .py file in skills/ is loaded at startup (files starting with "_"
are skipped — handy for templates and work in progress). Inside, any
function marked with @skill becomes something Orion can do:

    from orion import skill, say

    @skill(
        group="misc",
        description="Roll a dice.",
        examples=["roll a dice", "throw a die"],
        fast=[r"roll (?:a )?(?:dice|die)"],      # instant, no model
    )
    def cmd_roll_dice():
        say(f"It's a {random.randint(1, 6)}, sir.")

"Reload skills" re-reads the folder while Orion is running, so you can
add or edit a skill without restarting him. A skill file with a mistake
is skipped (the error is printed) — the rest still load.

See skills/README.md for the full guide.
────────────────────────────────────────────────────────────
"""

import importlib.util
import inspect
import json
import re
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock

from helpers.fast_path import normalise

SKILLS_DIR = Path(__file__).resolve().parent / "skills"

# The order skill groups appear in the router's list. Groups not named here
# go just before "chat", which is always last ("anything not matched above").
GROUP_ORDER = ["time", "weather", "system", "apps", "info", "music", "web",
               "timers", "todo", "calendar", "email", "misc", "orion", "memory"]

# While the full list of skills is shorter than this (characters), the router
# sees all of them every time — that's fastest, because the model can reuse
# the work it did on the same prompt last time. Past it, only the groups
# that relate to what you said are sent, so the prompt stays small.
ROUTER_FULL_LIST_CHARS = 16000


@dataclass
class Skill:
    name: str
    fn: object
    group: str
    description: str
    examples: list = field(default_factory=list)
    fast: list = field(default_factory=list)        # [(compiled regex, args builder)]
    needs_words: str | None = None                  # your words must match this
    check: object = None                            # check(args, said) -> see vet()
    file: str = ""


_lock      = RLock()
_pending   = []           # filled by @skill while a skill file is being loaded
_skills: dict[str, Skill] = {}
_hooks     = {"before": [], "after": []}
errors: list[str] = []    # files that failed to load last time


# ──────────────────────────────────────────────────────────
# DECORATORS (used inside skill files)
# ──────────────────────────────────────────────────────────
def skill(description: str, group: str = "misc", examples=None, fast=None,
          needs_words: str | None = None, check=None, name: str | None = None):
    """
    Mark a function as a skill.

    description  what it does, for the router (be clear about when NOT to use it)
    group        which shelf it goes on: "music", "time", "system"… (see GROUP_ORDER)
    examples     things you might say, e.g. ["flip a coin", "heads or tails"]
    fast         regexes that skip the model entirely. Must match the WHOLE phrase.
                 Either "pattern" (named groups become the arguments) or
                 ("pattern", lambda m: {...}) to build the arguments yourself.
    needs_words  only run if your words match this regex — for anything that
                 deletes, cancels or closes (the model sometimes adds those itself)
    check        check(args, said) for anything fancier: return the args to run
                 with (maybe changed), None to skip, or ("cmd_other", args) to
                 run something else instead
    name         defaults to the function's name
    """
    def mark(fn):
        _pending.append(dict(fn=fn, name=name or fn.__name__, group=group,
                             description=inspect.cleandoc(description),
                             examples=list(examples or []), fast=list(fast or []),
                             needs_words=needs_words, check=check))
        return fn
    return mark


def before_request(fn):
    """fn(user_input) -> True if it dealt with the request itself (nothing else runs).
    e.g. answering "yes" to "Shall I remember that?"."""
    _pending.append({"hook": "before", "fn": fn})
    return fn


def after_request(fn):
    """fn(user_input, calls) — runs after a request has been handled."""
    _pending.append({"hook": "after", "fn": fn})
    return fn


# ──────────────────────────────────────────────────────────
# LOADING
# ──────────────────────────────────────────────────────────
def _compile_fast(entry):
    if isinstance(entry, str):
        pattern, build = entry, (lambda m: {k: v for k, v in m.groupdict().items()
                                            if v is not None})
    else:
        pattern, build = entry
    return re.compile(rf"(?:{pattern})"), build


def load_skills() -> tuple[int, list[str]]:
    """(Re)load every skill file. Returns (number of skills, files that failed)."""
    global _skills, _hooks, errors
    with _lock:
        skills, hooks, failed = {}, {"before": [], "after": []}, []
        for path in sorted(SKILLS_DIR.glob("*.py")):
            if path.name.startswith("_"):
                continue
            mod_name = f"orion_skill_{path.stem}"
            _pending.clear()
            try:
                spec   = importlib.util.spec_from_file_location(mod_name, path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[mod_name] = module
                spec.loader.exec_module(module)
                found = list(_pending)
                for item in found:                         # check before accepting any
                    for f in item.get("fast", []):
                        _compile_fast(f)
            except Exception as e:
                failed.append(path.stem)
                print(f"[Skills] Couldn't load {path.name}: {type(e).__name__}: {e}")
                traceback.print_exc(limit=3)
                continue
            for item in found:
                if "hook" in item:
                    hooks[item["hook"]].append(item["fn"])
                    continue
                if item["name"] in skills:
                    print(f"[Skills] {item['name']} is defined twice — using the one in {path.name}")
                skills[item["name"]] = Skill(
                    name=item["name"], fn=item["fn"], group=item["group"],
                    description=item["description"], examples=item["examples"],
                    fast=[_compile_fast(f) for f in item["fast"]],
                    needs_words=item["needs_words"], check=item["check"], file=path.name)
        _pending.clear()
        _skills, _hooks, errors = skills, hooks, failed
        _full_prompt_cache.clear()
    print(f"[Skills] {len(skills)} skills loaded"
          + (f" — failed: {', '.join(failed)}" if failed else ""))
    return len(skills), failed


def get(name: str) -> Skill | None:
    return _skills.get(name)

def all_skills() -> list[Skill]:
    return list(_skills.values())

def hooks(kind: str) -> list:
    return list(_hooks[kind])


# ──────────────────────────────────────────────────────────
# FAST PATH (no model)
# ──────────────────────────────────────────────────────────
def match_fast(text: str) -> dict | None:
    """{"function": ..., "args": {...}} if a skill's fast pattern matches the
    whole phrase, otherwise None."""
    t = normalise(text)
    if not t:
        return None
    for s in _skills.values():
        for pattern, build in s.fast:
            m = pattern.fullmatch(t)
            if m:
                return {"function": s.name, "args": build(m)}
    return None


# ──────────────────────────────────────────────────────────
# GUARDS
# ──────────────────────────────────────────────────────────
def vet(name: str, args: dict, said: str):
    """
    Should this call run? Returns the (function, args) to run, or None to skip.
    `said` is what you actually said, lowercased.
    """
    s = _skills.get(name)
    if s is None:
        return None
    if s.needs_words and not re.search(s.needs_words, said):
        print(f"[Dispatch] Skipping {name} — you didn't ask for that")
        return None
    if s.check:
        result = s.check(dict(args), said)
        if result is None or result is False:
            return None
        if isinstance(result, tuple):
            return result
        args = result
    return name, args


# ──────────────────────────────────────────────────────────
# THE ROUTER'S PROMPT
# ──────────────────────────────────────────────────────────
ROUTER_RULES = """
You are ORION, an AI voice assistant inspired by J.A.R.V.I.S from Iron Man.
Your job is to decide which function to call based on what the user says.

You MUST respond with ONLY JSON in this exact format and nothing else:
{"function": "<function_name>", "args": {<argument_name>: <value>}}

If a function takes no arguments use: "args": {}
Do NOT include any explanation, greeting, markdown, or extra text — only the raw JSON.

SEVERAL REQUESTS: if the user asks for more than one thing, output one JSON
object per line, in the order they asked. e.g. "pause the music and set a 5 minute timer":
{"function": "cmd_pause_music", "args": {}}
{"function": "cmd_set_timer", "args": {"duration": "5 minutes", "label": "Timer"}}
If they list several separate items for the to-do list, use one cmd_todo_add per item.

FOLLOW-UPS: recent conversation may be included for context. Use it to understand
short follow-ups like "what about tomorrow", "make it 15", "cancel that", "do that".
e.g. after a weather report, "what about tomorrow" means a forecast for the same city;
after setting a 10 minute timer, "actually make it 15" means cmd_set_timer with
duration "15 minutes" and replace true. Questions about something Orion has just said
("what time is the first one?", "say that again") are cmd_chat — the answer is in the
conversation, so don't fetch it again. After a widget was closed, "open it back up" /
"show it again" means the command that shows that widget (e.g. cmd_calendar_read for
the calendar widget), NOT cmd_open_app. Only output functions for what the user is asking NOW — never
repeat earlier requests. Replies like "yes", "no", "thanks" are cmd_chat.

Available functions:
"""


def _arg_text(value) -> str:
    if value is None:
        return "None"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value)


def _signature(s: Skill) -> str:
    parts = []
    for p in inspect.signature(s.fn).parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        text = p.name
        if p.annotation is not inspect.Parameter.empty:
            text += f": {getattr(p.annotation, '__name__', str(p.annotation))}"
        if p.default is not inspect.Parameter.empty:
            text += f" = {_arg_text(p.default)}"
        parts.append(text)
    return f"{s.name}({', '.join(parts)})"


def _skill_text(s: Skill) -> str:
    lines = [_signature(s)] + ["    " + l if l else "" for l in s.description.splitlines()]
    if s.examples:
        lines.append("    e.g. " + ", ".join(f'"{e}"' for e in s.examples))
    return "\n".join(lines)


def _ordered() -> list[Skill]:
    rank = {g: i for i, g in enumerate(GROUP_ORDER)}
    def key(s: Skill):
        if s.group == "chat":
            return (2, 0, "")
        return (0, rank[s.group], "") if s.group in rank else (1, 0, s.group)
    return sorted(_skills.values(), key=key)       # sorted() keeps file order within a group


_full_prompt_cache = {}

def full_prompt() -> str:
    """Every skill — used while the list is short enough (see ROUTER_FULL_LIST_CHARS)."""
    if "full" not in _full_prompt_cache:
        _full_prompt_cache["full"] = ROUTER_RULES + "\n" + "\n\n".join(
            _skill_text(s) for s in _ordered()) + "\n"
    return _full_prompt_cache["full"]


_STOP = set("""the a an and or of to in on at for with my me i you it is are be this that
what whats how can could would should will do does please sir orion e g use only never
not any all as by from up into than then its just say tell""".split())

def _words(text: str) -> set[str]:
    out = set()
    for w in re.findall(r"[a-z]+", text.lower()):
        if len(w) >= 3 and w not in _STOP:
            out.add(w[:-1] if len(w) > 4 and w.endswith("s") else w)
    return out


def router_prompt(user_input: str, context: str = "") -> str:
    """The prompt the router model sees for this request."""
    full = full_prompt()
    if len(full) <= ROUTER_FULL_LIST_CHARS:
        return full
    # Lots of skills: only send the groups your words relate to (plus chat).
    said = _words(user_input + " " + context)
    chosen = []
    for s in _ordered():
        if s.group == "chat" or said & _words(f"{s.name.replace('_', ' ')} {s.description} "
                                              + " ".join(s.examples)):
            chosen.append(s)
    groups = {s.group for s in chosen}
    picked = [s for s in _ordered() if s.group in groups]
    if len(groups) <= 1:                     # only chat matched — show everything
        return full
    return ROUTER_RULES + "\n" + "\n\n".join(_skill_text(s) for s in picked) + "\n"
