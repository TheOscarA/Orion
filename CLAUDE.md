# Orion — notes for Claude Code

Orion MK2 is a local voice assistant (J.A.R.V.I.S. style) for Windows, written in
Python 3.13. It runs a small local model (Ollama) that routes what sir says to
**skills**: Python functions in `skills/`, one file per group. Read
`skills/README.md` before writing or changing a skill; it is the reference.

## Layout

- `main.py`: startup, microphone, UI window, phone link
- `brain.py`: dispatch: fast path, router, guards, running skills
- `orion.py`: the toolkit skills import from (`say`, `show_card`, …) and settings
- `skill_system.py`: the `@skill` decorator, loading, router prompt
- `skills/`: every skill. Files starting with `_` are not loaded
- `helpers/`: helper modules, imported as `import helpers.x as x`
- `tests/compare_models.py` + `tests/cases.py`: router tests

## Writing a new skill (the skill builder asks you for these)

Be honest first. If the skill is a bad idea, say so; don't write it to please.
It's a bad idea when an existing skill already does it, when web search or chat
already covers it (live facts, prices, rates), when it could do real harm
(deleting files, spending money, messaging people for sir, weakening security),
or when it can't work reliably on Windows.

Never write a new skill that overlaps an existing one. If the request is really a
change or an extra option for a skill Orion already has, the answer is
`update_existing` (name the file and the change), not a new skill.

When it is worth writing:

- One self-contained file. `from orion import skill, say, …` and nothing from
  other skill files.
- Function names start with `cmd_`, arguments have types and defaults.
- `description` says when to use it **and when not to** if it could be confused
  with an existing skill. Give 2–4 `examples` in sir's casual British English.
- Add `fast=` patterns only for exact, unambiguous phrases.
- Anything that deletes, closes, cancels or shuts down needs `needs_words`.
- Speak with `say()`: short, one or two sentences, ends with "sir" where natural.
  Show results with `show_card(title, lines)`.
- Every network call has a `timeout=` and a `try/except` that `say()`s a plain
  failure message. Never let an exception escape a `cmd_` function.
- No heavy work at import time; import heavy libraries inside the function.
- Standard library, `requests`, `psutil` and `pyautogui` are installed. Avoid
  anything else unless it's genuinely needed, and say so.
- Free services only, no API keys. Never hard-code secrets.
- No `print` for talking to sir, no `input()`, no infinite loops, no `eval`/`exec`.
- Windows only is fine (it's sir's laptop).

## Updating an existing skill (the skill builder asks for these too)

- Reply with the COMPLETE new file, not a patch.
- Keep every existing `cmd_` function, its name and its arguments, so nothing
  that works today stops working. Change only what's needed; keep the style.
- Don't widen what a skill can do to sir's laptop (deleting, running programs,
  sending things) unless that is exactly what he asked for, and say so in REASON.
- `skill_builder.py` is off limits.

## House rules

- Never commit or push. Sir pushes himself.
- Never touch `credentials.json`, `token.json`, `telegram.json`, `memory/`,
  `ui_settings.json`, `claude_usage.json` or `.env`. They're private.
