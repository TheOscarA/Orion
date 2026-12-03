"""
Long-term memory: "remember that…", "forget that", "what do you know about me",
and "Shall I remember that, sir?" after you mention something personal.
The memories themselves live in memory/profile.md and memory/notes.md
(see memory_control.py).
"""
import random
import re
import time

import helpers.memory_control as memory
from helpers.fast_path import is_just
from orion import (skill, before_request, after_request, say, speak, ask_model,
                   show_widget, router_context, stop_event, ui_update_memory)

_SAVED_LINES = ["I'll remember that, sir.", "Noted, sir.", "Consider it remembered, sir."]


def _save_memory(said: str) -> str:
    """Save what sir said as a fact. Returns what Orion should say."""
    if re.search(r"\b(?:password|passcode|pin)\b", said, re.I):
        return "I'd rather not keep passwords, sir. Somewhere safer would be wise."
    fact, kind = memory.make_fact(said, ask_model=ask_model)
    result = memory.add(fact, kind)
    ui_update_memory()
    if result == "known":
        return "I already know that, sir."
    if result == "empty":
        return "I'm not sure what to remember, sir."
    return random.choice(_SAVED_LINES)


@skill(group="memory", description="""
    Save something about the user to long-term memory. fact = what to remember,
    in the user's words ("" for "remember that" on its own).
    e.g. "remember that my sister is called Mia", "remember I take my coffee black"
    NOT for tasks or reminders: "remember to buy milk" / "remind me to…" is cmd_todo_add.
    """, needs_words=r"remember|memori|note|save|keep in mind|don't forget|make a note", fast=[
        (r"(?:remember|don't forget|keep in mind|note) (?:that|this|it)", lambda m: {"fact": ""}),
        (r"(?:remember|don't forget|keep in mind|make a note) that (?P<f>.+)", lambda m: {"fact": m.group("f")}),
    ])
def cmd_remember(fact: str = ""):
    # "Remember that" on its own means the last thing you said
    if not fact.strip() or re.fullmatch(r"(?:that|this|it)\W*", fact.strip(), re.I):
        fact = router_context[-1][0] if router_context else ""
    say(_save_memory(fact) if fact.strip() else "Remember what, sir?")


@skill(group="memory", description="""
    Delete something from long-term memory. thing = what to forget, or "" for
    "forget that" (the last thing remembered).
    e.g. "forget that", "forget my sister's name"
    """, needs_words=r"forget|delete|remove|erase|wipe|don't remember", fast=[
        (r"forget (?:that|it|this|what i (?:just )?said|the last (?:one|thing))", lambda m: {"thing": ""}),
    ])
def cmd_forget(thing: str = ""):
    gone = memory.forget(thing)
    ui_update_memory()
    say("Forgotten, sir." if gone else "I don't have anything like that saved, sir.")


@skill(group="memory", description="""
    Say and show what Orion remembers about the user.
    e.g. "what do you know about me", "what do you remember about me"
    """, fast=[r"what do you (?:know|remember) about me|what (?:have you|do you have) (?:remembered|saved)(?: about me)?"
               r"|(?:show|open) (?:me )?(?:your |my )?memor(?:y|ies)"])
def cmd_recall():
    """What Orion remembers — on screen, with a short spoken summary."""
    show_widget("memory", memory.all_memories())
    if memory.count() == 0:
        say("I haven't got anything saved about you yet, sir.")
        return
    # Read straight from the files — no model, so nothing can be made up
    facts = [_to_you(m["text"]) for m in memory.all_memories()]
    if len(facts) == 1:
        msg = f"So far, just that {facts[0]}. Tell me anything worth keeping, sir."
    else:
        shown = facts[:4]
        msg = "Here's what I've got, sir: " + ", ".join(shown[:-1]) + f", and {shown[-1]}."
        if len(facts) > 4:
            msg += f" Plus {len(facts) - 4} more on screen."
    say(msg)


def _to_you(fact: str) -> str:
    """"Sir's sister is called Mia." -> "your sister is called Mia" (for speaking)."""
    f = fact.strip().rstrip(".")
    m = re.fullmatch(r'Sir said: "(.*)"', f)
    if m:                                     # saved in his own words
        f = m.group(1)
        for a, b in [(r"\bI'm\b", "you're"), (r"\bI am\b", "you are"), (r"\bI've\b", "you've"),
                     (r"\bI\b", "you"), (r"\bmy\b", "your"), (r"\bme\b", "you"),
                     (r"\bmine\b", "yours")]:
            f = re.sub(a, b, f, flags=re.I)
        return f
    for a, b in [(r"^Sir's\b", "your"), (r"^Sir is\b", "you're"), (r"^Sir has\b", "you have"),
                 (r"^Sir\b", "you"), (r"\bSir's\b", "your"), (r"\bhis\b", "your"),
                 (r"\bhim\b", "you"), (r"\bhe\b", "you")]:
        f = re.sub(a, b, f, flags=re.I)
    # "you likes" -> "you like", "you supports" -> "you support"
    special = {"was": "were", "has": "have", "is": "are", "does": "do", "goes": "go"}
    def verb(m):
        w = m.group(1)
        if w in special:
            return "you " + special[w]
        return "you " + (w[:-1] if w.endswith("s") and not w.endswith("ss") else w)
    return re.sub(r"^you (\w+)\b", verb, f)


# ── "Shall I remember that, sir?" ─────────────────────────
# Offered after you mention something personal in conversation.
_offer: dict | None = None       # {"said": ..., "at": time}
_last_offer_at = 0.0
OFFER_GAP      = 120             # seconds between offers, so he doesn't nag
_YES = ["yes", "yeah", "yep", "yup", "sure", "go on", "please do", "do it", "yes please",
        "go ahead", "remember it", "save it", "ok", "okay", "please"]
_NO  = ["no", "nah", "nope", "no thanks", "no need", "don't", "not really", "leave it"]


@after_request
def _maybe_offer(user_input: str, calls: list[dict]):
    global _offer, _last_offer_at
    if stop_event.is_set() or any(c["function"] != "cmd_chat" for c in calls):
        return
    if time.time() - _last_offer_at < OFFER_GAP or not memory.worth_offering(user_input):
        return
    if memory.already_known(memory.simple_fact(user_input)[0]):
        return
    _offer         = {"said": user_input, "at": time.time()}
    _last_offer_at = time.time()
    speak("Shall I remember that, sir?")


@before_request
def _answer_offer(user_input: str) -> bool:
    """If Orion just asked "Shall I remember that?", handle yes / no."""
    global _offer
    offer, _offer = _offer, None
    if not offer or time.time() - offer["at"] > 60:
        return False
    if is_just(user_input, _YES):
        msg = _save_memory(offer["said"])
    elif is_just(user_input, _NO):
        msg = "Very well, sir."
    else:
        return False                   # moved on to something else
    print("[Dispatch] Answer to 'Shall I remember that?'")
    say(msg)
    return True
