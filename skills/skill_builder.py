"""
Orion writes and updates his own skills, with Claude Code (see helpers/skill_builder.py).

  • "make a skill that locks my laptop"                 a new skill
  • "update the weather skill so it gives wind direction" a change to an existing one
  • when he can't do something, he offers: "Want me to write a skill for it?"
  • when it's ready you see what it does, any risks, and the code (or, for an update,
    exactly what changes): "yes" applies it, "no" bins it, "change it so …" sends it
    back to Claude Code. "Undo that update" puts the old version back.
"""
import ast
import re
import sys
import time
from threading import Thread

import helpers.skill_builder as builder
from orion import (skill, before_request, say, speak, show_card, ui_add_conv,
                   request, play_sound)

REVIEW_ANSWER_WINDOW = 15 * 60    # plain "yes"/"no" count as answers for this long
OFFER_WINDOW         = 2 * 60     # …and for this long after "want me to write one?"

_YES_START = re.compile(r"^(?:oh |ok(?:ay)? |right |yeah |yes )*(?:yes|yeah|yep|yup|ye|sure|go on|go ahead|"
                        r"do it|ok(?:ay)?|please|add it|accept it|install it|keep it|sounds good|go for it|"
                        r"let'?s do it|crack on|why not|of course)\b", re.I)
_NO_START  = re.compile(r"^(?:oh |ok(?:ay)? |right )*(?:no|nah|nope|don'?t|do not|bin it|scrap it|leave it|"
                        r"cancel|never ?mind|forget it|not now|delete it|reject it)\b", re.I)
_ADD = re.compile(r"\b(?:add|install|keep|accept|approve)\b.{0,40}\bskill\b|\b(?:add|accept|install|approve) it\b", re.I)
_BIN = re.compile(r"\b(?:bin|delete|scrap|reject|discard)\b.{0,40}\bskill\b", re.I)
_CHANGE = re.compile(r"^(?:change it|make it|can you make it|tweak it|instead)\b", re.I)
SHORT = 9      # words — a longer sentence is probably something else, not an answer


_NOT = re.compile(r"\b(?:don'?t|do not|not|never|no|shouldn'?t|should i|shall i)\b", re.I)


def _wants_add(said: str) -> bool:
    tail = said.lower().split("yes", 1)[-1]          # "ok no I said… yes accept it" → "accept it"
    return bool(_ADD.search(said)) and not _NOT.search(tail)


def _wants_bin(said: str) -> bool:
    return bool(_BIN.search(said)) and not re.search(r"\b(?:don'?t|do not|not)\b", said, re.I)


def _is_yes(said: str) -> bool:
    return len(said.split()) <= SHORT and bool(_YES_START.match(said)) and not _NO_START.match(said)


def _is_no(said: str) -> bool:
    double = re.match(r"^(?:don'?t|do not) (?:bin|delete|scrap|reject|cancel)", said, re.I)   # "don't bin it" = keep
    return (len(said.split()) <= SHORT and bool(_NO_START.match(said))
            and not _wants_add(said) and not double)


def _tell(text: str, source: str, md: str | None = None, draft=None):
    """Tell sir something from the background, where he asked."""
    if source == "phone":
        from helpers import phone_link
        phone_link.send(builder.markdown(draft, with_code=False) if draft is not None else text)
        if draft is not None and draft.path and draft.path.exists():
            phone_link.send_document(draft.path, caption=f"{draft.name}.py")
        return
    if source == "chat":
        ui_add_conv("orion", md or text)      # chat mode shows the code as a code block
        return
    say(text)                                 # spoken; the code's on the card


def _show_draft(draft):
    if draft.kind == "update":
        show_card(f"Update · {draft.name}", builder.card_lines(draft), id="skill_update", code=draft.diff)
    else:
        show_card(f"New skill · {draft.name}", builder.card_lines(draft), id="new_skill", code=draft.code)


def _build_in_background(asked: str, source: str, extra: str = "", redo: bool = True,
                         kind: str = "new"):
    """redo: once added, do what sir originally asked (True when Orion offered because
    he couldn't do something; False when sir just asked for a skill / an update)."""
    builder.set_pending(stage="building", asked=asked, source=source, redo=redo)
    log = lambda m: print(f"[SkillBuilder] {m}")

    def run():
        try:
            draft = (builder.update if kind == "update" else builder.build)(asked, extra, progress=log)
            # Claude Code decides what it really is — a new skill or a change to an old one
            if draft.verdict.startswith("update") and draft.kind == "new":
                log(f"It's an update, not a new skill: {draft.reason}")
                draft = builder.update(asked, f"Note from the first look: {draft.reason}", progress=log)
            elif draft.verdict == "new_skill":
                log(f"It's a new skill, not an update: {draft.reason}")
                draft = builder.build(asked, extra, progress=log)
        except Exception as e:
            builder.clear_pending()
            log(f"Failed: {e}")
            play_sound("error")
            _tell(f"I couldn't get that done, sir. {e}", source)
            return
        if draft.verdict not in ("build", "update"):
            builder.clear_pending()
            _tell(f"Claude Code says no to that one, sir. {draft.reason}", source)
            return
        if draft.problems:
            builder.discard(draft)
            builder.clear_pending()
            what = "update" if draft.kind == "update" else "skill"
            _tell(f"I couldn't get that {what} working, sir. It kept failing its checks: "
                  + "; ".join(draft.problems[:2]), source)
            return
        builder.set_pending(stage="review", asked=asked, source=source, draft=draft, redo=redo)
        log(f"{'Update' if draft.kind == 'update' else 'Draft'} ready: {draft.path.relative_to(builder.ROOT)}")
        _show_draft(draft)
        _tell(builder.spoken_summary(draft), source, builder.markdown(draft), draft)

    Thread(target=run, daemon=True).start()


def _examples(draft) -> list[str]:
    try:
        for node in ast.walk(ast.parse(draft.code)):
            for kw in getattr(node, "keywords", []) or []:
                if kw.arg == "examples":
                    return [str(e) for e in ast.literal_eval(kw.value)]
    except Exception:
        pass
    return []


def _leftover_draft():
    """The newest draft in skills/_drafts (e.g. Orion restarted before you answered)."""
    files = sorted(builder.DRAFTS.glob("*.py"), key=lambda f: f.stat().st_mtime) \
        if builder.DRAFTS.exists() else []
    if not files:
        return None
    d = builder.Draft()
    d.name, d.code = files[-1].stem, files[-1].read_text(encoding="utf-8")
    if d.name.endswith(".update"):                         # an update waiting to be applied
        d.kind, d.target = "update", builder.SKILLS / f"{d.name.removesuffix('.update')}.py"
        builder.check_update(d)
    else:
        builder.check(d)
    return d


def _redo_request(asked: str, source: str):
    """After installing: do what sir originally asked, once this request is finished."""
    import brain

    def run():
        time.sleep(0.5)
        brain.dispatch(asked, typed=source != "voice", source=source)
    Thread(target=run, daemon=True).start()


@before_request
def _answer(user_input: str) -> bool:
    p = builder.pending
    if not p:
        if _wants_add(user_input) or _wants_bin(user_input):
            draft = _leftover_draft()                 # after a restart, the draft's still there
            if draft is None:
                return False
            if _wants_bin(user_input):
                builder.discard(draft)
                say("Binned, sir.")
                return True
            ok, msg = builder.apply(draft)
            say(msg)
            return True
        return False
    said = user_input.strip()
    age = time.time() - p["at"]

    if p["stage"] == "offer":
        if age > OFFER_WINDOW:
            builder.clear_pending()
            return False
        if _is_yes(said):
            say("Building a new skill for that, sir. I'll tell you when it's ready.")
            _build_in_background(p["asked"], p["source"])
            return True
        if _is_no(said):
            builder.clear_pending()
            say("Right you are, sir.")
            return True
        builder.clear_pending()                   # moved on to something else
        return False

    if p["stage"] == "review":
        draft = p["draft"]
        recent = age < REVIEW_ANSWER_WINDOW
        if _wants_add(said) or (recent and _is_yes(said)):
            ok, msg = builder.apply(draft)
            builder.clear_pending()
            if ok and not p.get("redo") and draft.kind == "new":
                examples = _examples(draft)
                msg += f" Try it: say “{examples[0]}”." if examples else ""
            say(msg)
            if ok and p.get("redo"):
                _redo_request(p["asked"], p["source"])
            return True
        if _wants_bin(said) or (recent and _is_no(said)):
            builder.discard(draft)
            builder.clear_pending()
            say("Binned, sir.")
            return True
        if recent and _CHANGE.match(said):
            say("Sending that back to Claude Code, sir. Give it a minute.")
            source = p["source"]
            redo = p.get("redo", True)
            builder.set_pending(stage="building", asked=p["asked"], source=source, redo=redo)

            def run():
                try:
                    new = builder.change(draft, said)
                except Exception as e:
                    builder.set_pending(stage="review", asked=p["asked"], source=source, draft=draft, redo=redo)
                    _tell(f"That change didn't work out, sir. {e}", source)
                    return
                builder.set_pending(stage="review", asked=p["asked"], source=source, draft=new, redo=redo)
                _show_draft(new)
                _tell(builder.spoken_summary(new), source, builder.markdown(new), new)
            Thread(target=run, daemon=True).start()
            return True
    return False


@skill(
    group="orion",
    description="""
        Have Claude Code write a NEW skill so Orion can do something he can't yet.
        ONLY when sir explicitly asks Orion to make, build, write or learn a new
        skill / ability. what = what the skill should do, in sir's words.
        NOT for doing the task itself.
    """,
    examples=["make a skill that locks my laptop", "write yourself a skill for currency conversion",
              "learn how to change my wallpaper"],
    needs_words=r"\b(?:skill|learn|teach yourself|ability)\b",
)
def cmd_build_skill(what: str):
    if _busy_reply():
        return
    say("Building a new skill for that, sir. I'll tell you when it's ready.")
    _build_in_background(what, request.source, extra="Sir asked for this skill directly.", redo=False)


def _busy_reply() -> bool:
    """Say why not, if a skill can't be started right now."""
    if not builder.available():
        say("I need Claude Code installed to write skills, sir, and I can't find it.")
        return True
    p = builder.pending
    if p and p["stage"] == "building":
        say("I'm already working on one, sir. One at a time.")
        return True
    if p and p["stage"] == "review":
        d = p["draft"]
        what = f"The update to {d.name.replace('_', ' ')}" if d.kind == "update" \
            else f"The {d.name.replace('_', ' ')} skill"
        say(f"{what} is still waiting for you, sir. Say yes or no to it first.")
        return True
    return False


@skill(
    group="orion",
    description="""
        Have Claude Code CHANGE one of Orion's existing skills (fix it, improve it,
        add an option). ONLY when sir explicitly asks to update / change / fix /
        improve a skill. change = what sir wants, in his words. Claude Code works out
        which skill. NOT for making a brand-new skill (that's cmd_build_skill).
    """,
    examples=["update the weather skill so it tells me the wind direction",
              "fix your timer skill so it says the label", "improve the news skill"],
    needs_words=r"\bskill\b",
)
def cmd_update_skill(change: str):
    if _busy_reply():
        return
    say("Working on that update, sir. I'll show you exactly what changes before anything's applied.")
    _build_in_background(change, request.source, extra="Sir asked for this update directly.",
                         redo=False, kind="update")


@skill(
    group="orion",
    description="""
        Undo the last skill update: put the previous version of that skill back.
    """,
    examples=["undo that update", "put the old version back", "revert the skill update"],
    fast=[r"(?:undo|revert|roll ?back) (?:that|the|your) (?:last )?(?:skill )?update"],
    needs_words=r"\b(?:undo|revert|roll ?back|put (?:the )?old)\b",
)
def cmd_undo_skill_update():
    say(builder.undo_last_update())
