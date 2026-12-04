"""
ORION MK2 — helpers/skill_builder.py
────────────────────────────────────────────────────────────
Orion grows his own skills, with Claude Code doing the writing.

  1. Orion can't do something (or sir says "make a skill for …")
  2. Claude Code (headless, your Claude plan) first decides honestly whether a
     skill is a good idea. If not, it says why, and nothing is written.
  3. If yes, it writes the code. It's only allowed to READ the project;
     Orion saves the code himself, as a draft in skills/_drafts/ (never loaded).
  4. Orion checks the draft: valid Python, loads as a skill, the router picks
     it for its own examples, and he flags anything risky (internet, files,
     running programs, installs). Problems go back to Claude Code to fix.
  5. Sir sees the summary, the flags and the full code, and says yes or no.
     Yes: it moves into skills/, skills reload, and the original request runs.

Nothing here costs money as long as Claude Code is logged in with your Claude
account (not an API key). It does use some of your plan's usage per skill.
────────────────────────────────────────────────────────────
"""
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from threading import Lock

ROOT   = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
DRAFTS = SKILLS / "_drafts"

CLAUDE_TIMEOUT = 420     # seconds for one Claude Code run
MAX_FIXES      = 2       # times a draft goes back to Claude Code to fix
MAX_TURNS      = 25

_busy = Lock()           # one skill at a time


# ──────────────────────────────────────────────────────────
# STATE — what's waiting on sir (kept here so "reload skills" doesn't lose it)
# ──────────────────────────────────────────────────────────
pending: dict | None = None
"""
{"stage": "offer" | "building" | "review",
 "asked": what sir said, "source": "voice"/"chat"/"phone",
 "at": when this stage started,
 + for review: "draft": Draft}
"""


def set_pending(**p):
    global pending
    pending = dict(p, at=time.time())


def clear_pending():
    global pending
    pending = None


def offer(asked: str, source: str) -> str:
    """Orion couldn't do something: offer to write a skill. Returns the line to say, or ''."""
    if not available() or (pending and pending["stage"] != "offer"):
        return ""
    set_pending(stage="offer", asked=asked, source=source)
    return "Want me to write a skill for it?"


# ──────────────────────────────────────────────────────────
# CLAUDE CODE
# ──────────────────────────────────────────────────────────
def claude_exe() -> str | None:
    found = shutil.which("claude")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / ("claude.exe" if os.name == "nt" else "claude")
    return str(local) if local.exists() else None


def available() -> bool:
    return claude_exe() is not None


_ASK = """Orion (this project) can't do something sir asked for. You may be asked to
write ONE new skill for it. Read CLAUDE.md and skills/README.md first, then
skills/_example_skill.py and any existing skill that's close to this request.

Sir said to Orion: "{asked}"
{extra}

STEP 1. Decide honestly (see CLAUDE.md). Check the existing skills first.
  build            a NEW skill is the right answer
  update_existing  it really belongs in a skill Orion already has (a change or an
                   extra option for it). Never write a second skill that overlaps one.
  dont_build       a bad idea, or already covered (web search, chat, an existing skill
                   that can already do it). Don't write it just because you were asked.

STEP 2. Reply in EXACTLY this format and nothing else:

VERDICT: build   (or: update_existing, or: dont_build)
REASON: one or two plain sentences for sir. For update_existing, name the skill file
        and the change. If it's a bad idea, say "bad idea" and why.
NAME: short_snake_case_file_name   (only if build)
SUMMARY: one sentence telling sir what the skill does   (only if build)
```python
the complete skill file   (only if build)
```

Do NOT create or edit any files and do not run anything. Only reply with the
text above; Orion saves and checks the code himself."""

_FIX = """Orion checked your draft and found problems:

{problems}

Fix them and reply again in exactly the same format (VERDICT / REASON / NAME /
SUMMARY / the complete file in one ```python block). Don't create or edit files."""

_CHANGE = """Sir wants this change to the draft: "{change}"

If the change is a bad idea, keep VERDICT: build but say so in REASON and leave
the code as it was. Otherwise apply it. Reply in exactly the same format."""


_UPDATE = """Sir wants a change to one of Orion's EXISTING skills. Read CLAUDE.md
and skills/README.md, then find the right file in skills/ yourself.

Sir said to Orion: "{asked}"
{extra}

STEP 1. Decide honestly (see CLAUDE.md):
  update      the change makes sense in that file
  dont_update a bad idea, already does it, or it would break something. Say why.
  new_skill   it isn't really a change to an existing skill after all

STEP 2. Reply in EXACTLY this format and nothing else:

VERDICT: update   (or: dont_update, or: new_skill)
REASON: one or two plain sentences for sir. If it's a bad idea, say "bad idea" and why.
FILE: skills/the_file.py   (only if update)
SUMMARY: one sentence telling sir what changes   (only if update)
```python
the COMPLETE new version of that file   (only if update)
```

Keep every existing cmd_ function, its name and its arguments working; change
only what's needed and keep the file's style. Do NOT create or edit any files and
do not run anything. Orion saves, tests and backs it up himself."""

PROTECTED = {"skill_builder.py"}      # Orion may not rewrite the thing that rewrites him


def _run_claude(prompt: str, session: str | None = None) -> tuple[str, str | None]:
    """Ask Claude Code. Returns (reply text, session id). Raises RuntimeError."""
    exe = claude_exe()
    if not exe:
        raise RuntimeError("Claude Code isn't installed (no 'claude' command)")
    cmd = [exe, "-p", "--output-format", "json", "--max-turns", str(MAX_TURNS),
           "--allowedTools", "Read,Glob,Grep",
           "--disallowedTools", "Write,Edit,MultiEdit,NotebookEdit,Bash,WebFetch,WebSearch"]
    if session:
        cmd += ["--resume", session]
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)        # always your Claude plan, never a paid key
    try:
        out = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                             encoding="utf-8", errors="replace", cwd=ROOT, env=env,
                             timeout=CLAUDE_TIMEOUT,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError("Claude Code took too long")
    try:
        data = json.loads(out.stdout)
    except Exception:
        err = (out.stderr or out.stdout or "").strip()[:300]
        raise RuntimeError(f"Claude Code didn't answer properly: {err or 'no output'}")
    if data.get("is_error"):
        raise RuntimeError(f"Claude Code: {str(data.get('result') or data.get('subtype'))[:300]}")
    return str(data.get("result") or ""), data.get("session_id")


# ──────────────────────────────────────────────────────────
# READING CLAUDE CODE'S REPLY
# ──────────────────────────────────────────────────────────
class Draft:
    def __init__(self):
        self.verdict = ""
        self.reason = ""
        self.name = ""
        self.summary = ""
        self.code = ""
        self.session: str | None = None
        self.flags: list[tuple[str, str]] = []     # (level "warn"/"danger", text)
        self.checks: list[str] = []                # what passed
        self.problems: list[str] = []              # what failed (hard)
        self.router_note = ""                      # soft: router didn't pick it
        self.skill_names: list[str] = []
        self.path: Path | None = None
        # updates
        self.kind = "new"                          # "new" or "update"
        self.target: Path | None = None            # the skill file being changed
        self.old_code = ""
        self.diff = ""
        self.tests = ""                            # e.g. "8 still pass, 1 was already failing"


def _field(text: str, name: str) -> str:
    m = re.search(rf"^\s*\**{name}\**\s*:\s*(.+)$", text, re.I | re.M)
    return m.group(1).strip() if m else ""


def _parse(reply: str, draft: Draft):
    draft.verdict = _field(reply, "VERDICT").lower().replace("'", "").replace(" ", "_")
    draft.reason  = _field(reply, "REASON")
    draft.summary = _field(reply, "SUMMARY") or draft.summary
    name = re.sub(r"[^a-z0-9_]", "", _field(reply, "NAME").lower().removesuffix(".py"))
    draft.name = name or draft.name
    f = _field(reply, "FILE").strip("` ").replace("\\", "/")
    if f:
        draft.target = SKILLS / Path(f).name
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", reply, re.S)
    if m:
        draft.code = m.group(1).rstrip() + "\n"


# ──────────────────────────────────────────────────────────
# CHECKS
# ──────────────────────────────────────────────────────────
_NET   = {"requests", "urllib", "http", "socket", "httpx", "aiohttp", "websocket", "ftplib", "smtplib"}
_RUN   = {"subprocess", "os.system", "os.popen", "os.startfile", "Popen", "ShellExecute"}
_DEL   = {"remove", "unlink", "rmtree", "rmdir", "removedirs", "send2trash"}
_EVAL  = {"eval", "exec", "compile", "__import__"}
_HAVE  = set(sys.builtin_module_names) | {"orion", "helpers"}


def _scan(code: str, tree: ast.AST) -> list[tuple[str, str]]:
    """Plain-English flags for anything sir should know about."""
    flags, imports, calls = [], set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                calls.add(f.id)
            elif isinstance(f, ast.Attribute):
                calls.add(f.attr)
                if isinstance(f.value, ast.Name):
                    calls.add(f"{f.value.id}.{f.attr}")
    writes = "write_text" in calls or "write_bytes" in calls or \
        re.search(r"open\([^)]*['\"][wax]b?\+?['\"]", code)

    if imports & _NET:
        flags.append(("warn", "Uses the internet"))
    if calls & _RUN or "subprocess" in imports:
        flags.append(("danger", "Runs programs or commands on your laptop"))
    if calls & _DEL or "shutil.rmtree" in calls:
        flags.append(("danger", "Can delete files"))
    if writes:
        flags.append(("warn", "Writes files"))
    if calls & _EVAL:
        flags.append(("danger", "Runs code it builds on the fly (eval/exec)"))
    if re.search(r"\bpip\b|install", code, re.I) and "subprocess" in imports:
        flags.append(("danger", "Tries to install packages"))
    missing = sorted(m for m in imports
                     if m not in _HAVE and importlib.util.find_spec(m) is None)
    if missing:
        flags.append(("warn", f"Needs installing first: pip install {' '.join(missing)}"))
    return flags


def _load_test(path: Path, draft: Draft, replacing: str = ""):
    """Load the draft like a real skill, without adding it to Orion."""
    import skill_system
    with skill_system._lock:
        skill_system._pending.clear()
        mod_name = f"orion_skill_draft_{path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            found = list(skill_system._pending)
            for item in found:
                for f in item.get("fast", []):
                    skill_system._compile_fast(f)
        except Exception as e:
            draft.problems.append(f"Loading it fails: {type(e).__name__}: {e}")
            return []
        finally:
            skill_system._pending.clear()
            sys.modules.pop(mod_name, None)
    skills = [i for i in found if "hook" not in i]
    if not skills:
        draft.problems.append("No @skill function found (it needs a cmd_… function with @skill).")
    for i in skills:
        if not i["name"].startswith("cmd_"):
            draft.problems.append(f"{i['name']} must start with cmd_.")
        existing = skill_system.get(i["name"])
        if existing and existing.file != replacing:
            draft.problems.append(f"{i['name']} already exists in skills/{skill_system.get(i['name']).file}. "
                                  f"Use a different name.")
        if len((i.get("description") or "").strip()) < 15:
            draft.problems.append(f"{i['name']} needs a proper description.")
    return skills


def _router_test(skills: list[dict], draft: Draft):
    """Would Orion's router actually pick the new skill? (soft check)"""
    import brain
    import skill_system
    from helpers.streaming_control import stream_function_call
    from orion import AI_MODEL
    new = [skill_system.Skill(name=i["name"], fn=i["fn"], group=i["group"],
                              description=i["description"], examples=i["examples"],
                              fast=[], needs_words=None, check=None, file="draft")
           for i in skills]
    prompt = skill_system.full_prompt() + "\n\n" + "\n\n".join(skill_system._skill_text(s) for s in new) + "\n"
    names = {s.name for s in new}
    examples = [e for s in new for e in (s.examples or [])][:3]
    if not examples:
        draft.router_note = "It has no examples, so I couldn't test whether I'd pick it."
        return
    misses = []
    for ex in examples:
        raw = stream_function_call(ex, prompt, model=AI_MODEL)
        picked = []
        for line in re.findall(r"\{.*?\"function\"\s*:\s*\"([\w]+)\"", raw or ""):
            picked.append(line if line.startswith("cmd_") else "cmd_" + line)
        if not names & set(picked):
            misses.append(f'"{ex}" → {picked or "nothing"}')
            overlap = [p for p in picked if p != "cmd_chat" and skill_system.get(p)]
            if overlap:
                f = ("warn", f"Might overlap {overlap[0]} (skills/{skill_system.get(overlap[0]).file})")
                if f not in draft.flags:
                    draft.flags.append(f)
    if misses:
        draft.router_note = ("The router didn't pick it for: " + "; ".join(misses)
                             + ". Make the description and examples clearer.")
    else:
        draft.checks.append("router picks it")


def check(draft: Draft):
    draft.flags, draft.checks, draft.problems, draft.router_note = [], [], [], ""
    if not draft.code.strip():
        draft.problems.append("There's no code block in your reply.")
        return
    if not draft.name:
        draft.name = "new_skill"
    try:
        tree = ast.parse(draft.code)
    except SyntaxError as e:
        draft.problems.append(f"Syntax error on line {e.lineno}: {e.msg}")
        return
    draft.checks.append("valid Python")
    draft.flags = _scan(draft.code, tree)

    DRAFTS.mkdir(parents=True, exist_ok=True)
    draft.path = DRAFTS / f"{draft.name}.py"
    draft.path.write_text(draft.code, encoding="utf-8")
    if any("Needs installing" in t for _, t in draft.flags):
        draft.checks.append("not load-tested (needs a package installed first)")
        return
    skills = _load_test(draft.path, draft)
    if draft.problems:
        return
    draft.checks.append("loads as a skill")
    draft.skill_names = [i["name"] for i in skills]
    try:
        _router_test(skills, draft)
    except Exception as e:
        draft.router_note = f"Couldn't test the router: {e}"


# ──────────────────────────────────────────────────────────
# THE WHOLE JOB
# ──────────────────────────────────────────────────────────
def build(asked: str, extra: str = "", progress=None) -> Draft:
    """Ask Claude Code for a skill, check it, and let it fix problems. Slow (minutes)."""
    say_ = progress or (lambda msg: None)
    with _busy:
        draft = Draft()
        reply, draft.session = _run_claude(_ASK.format(asked=asked, extra=extra))
        _parse(reply, draft)
        if draft.verdict != "build":
            return draft
        for attempt in range(MAX_FIXES + 1):
            check(draft)
            fixable = draft.problems or (draft.router_note and "didn't pick" in draft.router_note)
            if not fixable or attempt == MAX_FIXES:
                break
            say_(f"Fixing a few things in the draft (try {attempt + 1})…")
            problems = "\n".join(f"- {p}" for p in draft.problems + ([draft.router_note] if draft.router_note else []))
            reply, draft.session = _run_claude(_FIX.format(problems=problems), draft.session)
            _parse(reply, draft)
        return draft


def change(draft: Draft, what: str) -> Draft:
    """Sir asked for a change to the draft."""
    with _busy:
        reply, draft.session = _run_claude(_CHANGE.format(change=what), draft.session)
        _parse(reply, draft)
        (check_update if draft.kind == "update" else check)(draft)
        return draft


def install(draft: Draft) -> tuple[bool, str]:
    """Move the draft into skills/ and reload. (ok, message)"""
    import skill_system
    if draft.problems or not draft.path or not draft.path.exists():
        return False, "That draft didn't pass its checks, sir, so I won't add it."
    target = SKILLS / f"{draft.name}.py"
    if target.exists():
        return False, f"There's already a skills/{target.name}, sir. I won't overwrite it."
    shutil.move(str(draft.path), target)
    count, failed = skill_system.load_skills()
    if draft.name in failed:
        shutil.move(str(target), draft.path)          # put it back as a draft
        skill_system.load_skills()
        return False, "It wouldn't load with the rest of my skills, sir, so I've left it as a draft."
    return True, f"Added. I now have {count} skills, sir."


def discard(draft: Draft | None):
    if draft and draft.path and draft.path.exists():
        draft.path.unlink()


def apply(draft: Draft) -> tuple[bool, str]:
    """Add a new skill or apply an update, whichever the draft is."""
    return install_update(draft) if draft.kind == "update" else install(draft)


# ──────────────────────────────────────────────────────────
# UPDATING AN EXISTING SKILL
# ──────────────────────────────────────────────────────────
BACKUPS   = SKILLS / "_backup"
LAST_FILE = BACKUPS / "last_update.json"


def _calls_from(raw: str) -> list[dict]:
    """The function calls in a router reply (without needing the skills registered)."""
    raw = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S)
    dec, i, calls = json.JSONDecoder(), 0, []
    while i < len(raw):
        j = raw.find("{", i)
        if j < 0:
            break
        try:
            obj, i = dec.raw_decode(raw, j)
        except json.JSONDecodeError:
            i = j + 1
            continue
        for o in (obj if isinstance(obj, list) else [obj]):
            if isinstance(o, dict) and isinstance(o.get("function"), str):
                name = o["function"]
                calls.append({"function": name if name.startswith("cmd_") else "cmd_" + name,
                              "args": o.get("args") if isinstance(o.get("args"), dict) else {}})
    return calls


def _skill_objs(items: list[dict], file: str):
    import skill_system
    return [skill_system.Skill(name=i["name"], fn=i["fn"], group=i["group"],
                               description=i["description"], examples=i["examples"],
                               fast=[], needs_words=None, check=None, file=file) for i in items]


def _prompt_with(file: str, replacement) -> str:
    """The router's skill list, with one file's skills swapped for `replacement`."""
    import skill_system
    others = [s for s in skill_system._ordered() if s.file != file]
    return skill_system.ROUTER_RULES + "\n" + "\n\n".join(
        skill_system._skill_text(s) for s in others + list(replacement)) + "\n"


def _cases_for(names: set[str], skills) -> list[dict]:
    """Router tests that involve these skills: tests/cases.py + each skill's examples."""
    cases = []
    try:
        spec = importlib.util.spec_from_file_location("orion_test_cases", ROOT / "tests" / "cases.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for c in mod.ROUTER_CASES:
            options = c["expect"] if isinstance(c["expect"][0], list) else [c["expect"]]
            if names & {f for opt in options for f in opt}:
                cases.append(dict(c, options=options))
    except Exception as e:
        print(f"[SkillBuilder] tests/cases.py not used: {e}")
    seen = {c["text"].lower() for c in cases}
    for s in skills:
        for ex in (s.examples or [])[:3]:
            if ex.lower() not in seen:
                cases.append(dict(text=ex, options=[[s.name]], check=None, context=""))
    return cases[:14]


def _passes(case: dict, prompt: str) -> bool:
    import skill_system
    from helpers.streaming_control import stream_function_call
    from orion import AI_MODEL
    if skill_system.match_fast(case["text"]):
        return True                        # the fast path answers it, no router involved
    raw = stream_function_call(case["text"], prompt, model=AI_MODEL, context=case.get("context", ""))
    calls = _calls_from(raw)
    if [c["function"] for c in calls] not in case["options"]:
        return False
    try:
        return not case.get("check") or bool(case["check"](calls))
    except Exception:
        return False


def _regression_test(draft: Draft, old_items: list[dict], new_items: list[dict]):
    """Run the related router tests on the old and the new version. Anything that
    passed before and fails now is a problem; things that already failed aren't."""
    file = draft.target.name
    old_skills, new_skills = _skill_objs(old_items, file), _skill_objs(new_items, file)
    cases = _cases_for({i["name"] for i in old_items + new_items}, old_skills + new_skills)
    if not cases:
        draft.tests = "no tests for this skill"
        return
    before, after = _prompt_with(file, old_skills), _prompt_with(file, new_skills)
    broke, already, kept = [], 0, 0
    for c in cases:
        was = _passes(c, before)
        now = _passes(c, after)
        if was and not now:
            broke.append(c["text"])
        elif not was:
            already += 1
        else:
            kept += 1
    draft.tests = f"{kept} still pass" + (f", {already} were already failing" if already else "")
    if broke:
        draft.problems.append("The update breaks requests that worked before: "
                              + "; ".join(f'"{t}"' for t in broke[:4]))
    else:
        draft.checks.append(f"tests: {draft.tests}")


def check_update(draft: Draft):
    import skill_system
    draft.flags, draft.checks, draft.problems, draft.router_note = [], [], [], ""
    t = draft.target
    if not t or t.parent != SKILLS or not t.exists() or t.name.startswith("_"):
        draft.problems.append(f"FILE must be an existing skill file in skills/ (got {t}).")
        return
    if t.name in PROTECTED:
        draft.problems.append(f"{t.name} is off limits: Orion doesn't rewrite his skill builder.")
        return
    if not draft.code.strip():
        draft.problems.append("There's no code block in your reply.")
        return
    try:
        tree = ast.parse(draft.code)
    except SyntaxError as e:
        draft.problems.append(f"Syntax error on line {e.lineno}: {e.msg}")
        return
    draft.checks.append("valid Python")
    draft.old_code = t.read_text(encoding="utf-8")
    draft.name = t.stem
    old_flags = set(_scan(draft.old_code, ast.parse(draft.old_code)))
    draft.flags = [(lvl, txt if (lvl, txt) in old_flags else f"NEW: {txt}") for lvl, txt in _scan(draft.code, tree)]
    import difflib
    draft.diff = "".join(difflib.unified_diff(
        draft.old_code.splitlines(keepends=True), draft.code.splitlines(keepends=True),
        fromfile=f"{t.name} (now)", tofile=f"{t.name} (updated)", n=2))
    if not draft.diff:
        draft.problems.append("The new version is identical to the old one.")
        return

    DRAFTS.mkdir(parents=True, exist_ok=True)
    draft.path = DRAFTS / f"{t.stem}.update.py"
    draft.path.write_text(draft.code, encoding="utf-8")
    old_items = [{"name": s.name, "fn": s.fn, "group": s.group, "description": s.description,
                  "examples": s.examples} for s in skill_system.all_skills() if s.file == t.name]
    if any("Needs installing" in txt for _, txt in draft.flags):
        draft.checks.append("not load-tested (needs a package installed first)")
        return
    new_items = _load_test(draft.path, draft, replacing=t.name)
    if draft.problems:
        return
    lost = {i["name"] for i in old_items} - {i["name"] for i in new_items}
    if lost:
        draft.problems.append(f"The update removes skills that exist now: {', '.join(sorted(lost))}. Keep them.")
        return
    draft.checks.append("loads, nothing lost")
    try:
        _regression_test(draft, old_items, new_items)
    except Exception as e:
        draft.router_note = f"Couldn't run the router tests: {e}"


def update(asked: str, extra: str = "", progress=None) -> Draft:
    """Ask Claude Code to change an existing skill, check it, let it fix problems."""
    say_ = progress or (lambda msg: None)
    with _busy:
        draft = Draft()
        draft.kind = "update"
        reply, draft.session = _run_claude(_UPDATE.format(asked=asked, extra=extra))
        _parse(reply, draft)
        if draft.verdict != "update":
            return draft
        for attempt in range(MAX_FIXES + 1):
            check_update(draft)
            if not draft.problems or attempt == MAX_FIXES:
                break
            say_(f"Fixing the update (try {attempt + 1})…")
            problems = "\n".join(f"- {p}" for p in draft.problems)
            reply, draft.session = _run_claude(_FIX.format(problems=problems), draft.session)
            _parse(reply, draft)
        return draft


def install_update(draft: Draft) -> tuple[bool, str]:
    """Back up the old file, put the new one in, reload. Rolls back if it won't load."""
    import skill_system
    if draft.problems or not draft.path or not draft.path.exists() or not draft.target:
        return False, "That update didn't pass its checks, sir, so I won't apply it."
    if draft.target.read_text(encoding="utf-8") != draft.old_code:
        return False, "That skill has changed since the update was written, sir. Ask again."
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup = BACKUPS / f"{draft.target.stem}.{time.strftime('%Y%m%d-%H%M%S')}.py"
    shutil.copy2(draft.target, backup)
    shutil.copy2(draft.path, draft.target)
    count, failed = skill_system.load_skills()
    if draft.target.stem in failed:
        shutil.copy2(backup, draft.target)
        skill_system.load_skills()
        return False, "The update wouldn't load with the rest of my skills, sir, so I've put the old one back."
    draft.path.unlink(missing_ok=True)
    LAST_FILE.write_text(json.dumps({"file": draft.target.name, "backup": backup.name,
                                     "at": time.time()}), encoding="utf-8")
    return True, f"Updated {draft.target.stem.replace('_', ' ')}, sir. Say “undo that update” if you don't like it."


def undo_last_update() -> str:
    import skill_system
    try:
        last = json.loads(LAST_FILE.read_text(encoding="utf-8"))
    except Exception:
        return "There's no update to undo, sir."
    backup, target = BACKUPS / last["backup"], SKILLS / last["file"]
    if not backup.exists():
        return "I can't find the backup for that update, sir."
    shutil.copy2(backup, target)
    skill_system.load_skills()
    LAST_FILE.unlink(missing_ok=True)
    return f"Done, sir. {target.stem.replace('_', ' ')} is back to how it was."


# ──────────────────────────────────────────────────────────
# PRESENTING IT
# ──────────────────────────────────────────────────────────
def card_lines(draft: Draft) -> list[str]:
    if draft.kind == "update":
        lines = [draft.summary or "(no summary)"]
        if draft.reason:
            lines.append(f"Claude Code: {draft.reason}")
        lines += [("⚠ " if lvl == "danger" else "• ") + txt for lvl, txt in draft.flags]
        if draft.checks:
            lines.append("Checks: " + " · ".join(draft.checks))
        if draft.router_note:
            lines.append("Note: " + draft.router_note)
        if draft.problems:
            lines.append("Still failing: " + "; ".join(draft.problems))
        lines.append("Lit-up lines are new, faded crossed-out lines go. Say “yes” to apply it, “no” to bin it.")
        return lines
    lines = [draft.summary or "(no summary)"]
    if draft.reason:
        lines.append(f"Claude Code: {draft.reason}")
    for level, text in draft.flags:
        lines.append(("⚠ " if level == "danger" else "• ") + text)
    if not draft.flags:
        lines.append("✓ No internet, files, programs or installs")
    if draft.checks:
        lines.append("Checks: " + " · ".join(draft.checks))
    if draft.router_note:
        lines.append("Note: " + draft.router_note)
    if draft.problems:
        lines.append("Still failing: " + "; ".join(draft.problems))
    lines.append("Say “yes” to add it, “no” to bin it, or “change it so …”.")
    return lines


def spoken_summary(draft: Draft) -> str:
    def said(t):
        t = t.lower()
        if t.startswith("needs installing"):
            return "needs something installing first"
        return t.split(" (")[0]
    risky = [said(t) for lvl, t in draft.flags if lvl == "danger"]
    other = [said(t) for lvl, t in draft.flags if lvl == "warn"]
    if draft.kind == "update":
        s = f"Update ready for {draft.name.replace('_', ' ')}. {draft.summary.rstrip('.')}."
        new_risks = [said(t[5:]) for lvl, t in draft.flags if t.startswith("NEW: ")]
        if new_risks:
            s += f" Heads up: it now {' and '.join(new_risks)}."
        if draft.tests:
            s += f" Tests: {draft.tests}."
        return s + " The changes are on the card. Shall I apply it, sir?"
    s = f"New skill ready: {draft.name.replace('_', ' ')}. {draft.summary.rstrip('.')}."
    if risky:
        s += f" Be aware: it {' and '.join(risky)}."
    elif other:
        s += f" It {' and '.join(other)}."
    if draft.router_note:
        s += " I'm not sure I'll always pick it, mind."
    return s + " The code's on the card. Shall I add it, sir?"


def markdown(draft: Draft, with_code: bool = True) -> str:
    if draft.kind == "update":
        out = [f"**Update ready: {draft.name}**", "", draft.summary]
        if draft.reason:
            out += ["", f"_Claude Code:_ {draft.reason}"]
        if draft.flags:
            out += [""] + [("⚠ " if lvl == "danger" else "• ") + t for lvl, t in draft.flags]
        if draft.checks:
            out += ["", "Checks: " + " · ".join(draft.checks)]
        if with_code:
            out += ["", "```diff", draft.diff.rstrip(), "```"]
        out += ["", "Say **yes** to apply it or **no** to bin it. **Undo that update** puts it back later."]
        return "\n".join(out)
    out = [f"**New skill ready: {draft.name}**", "", draft.summary]
    if draft.reason:
        out += ["", f"_Claude Code:_ {draft.reason}"]
    out.append("")
    out += [("⚠ " if lvl == "danger" else "• ") + t for lvl, t in draft.flags] or ["✓ No internet, files, programs or installs"]
    if draft.checks:
        out += ["", "Checks: " + " · ".join(draft.checks)]
    if draft.router_note:
        out += ["", "Note: " + draft.router_note]
    if with_code:
        out += ["", f"`skills/_drafts/{draft.name}.py`", "```python", draft.code.rstrip(), "```"]
    out += ["", "Say **yes** to add it, **no** to bin it, or **change it so …**"]
    return "\n".join(out)
