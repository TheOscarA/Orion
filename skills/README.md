# Orion's skills

Everything Orion can do lives in this folder, one file per group of skills
(`music.py`, `timers.py`, `weather.py`…). Orion loads every `.py` file here
when he starts. Files whose names start with `_` are skipped, which is handy
for templates and half-finished work.

## Adding a skill

1. Copy `_example_skill.py`, give it a new name (e.g. `dice.py`) and edit it.
2. Say **"reload skills"**. Orion reads the folder again, with no restart.
3. Try it. If something's wrong, fix the file and reload again.

If a file has a mistake, Orion says which one didn't load and prints the error
in the terminal. The rest of his skills keep working.

## Anatomy of a skill

```python
import random
from orion import skill, say, show_card

@skill(
    group="misc",                          # which shelf it sits on (see below)
    description="Roll a dice.",            # what the router reads — be clear
    examples=["roll a dice", "throw a die"],
    fast=[r"roll (?:a )?(?:dice|die)"],    # optional: exact phrases, no model
)
def cmd_roll_dice(sides: int = 6):
    n = random.randint(1, int(sides))
    show_card("Dice", f"Rolled a {n}")
    say(f"It's a {n}, sir.")
```

- **The function name** is what the router calls. Start it with `cmd_`.
- **Arguments** become what the router fills in. Give them types and defaults
  (`sides: int = 6`), and say in the description what they mean.
- **`description`** is the most important part. Say when to use it, and when
  *not* to if it could be confused with another skill. The existing skills are
  good examples.

## Options for `@skill`

| option | what it does |
|---|---|
| `group` | `time`, `weather`, `system`, `apps`, `info`, `music`, `web`, `timers`, `todo`, `calendar`, `email`, `misc`, `orion`, `memory`, or a new name of your own |
| `description` | what the router reads to decide whether to use it |
| `examples` | things you might say; added to the description |
| `fast` | regexes for exact phrases that skip the model, so they're instant. They must match the **whole** phrase. "Orion, can you…" and "…please" are stripped first. Named groups become arguments: `r"roll a (?P<sides>\d+) sided dice"`. To build the arguments yourself: `(r"pattern", lambda m: {...})` |
| `needs_words` | a regex your words must match, or the skill won't run. Use it for anything that deletes, cancels, closes or shuts down, because small models sometimes add those on their own |
| `check` | `check(args, said)` for anything fancier: return the args to use (changed if you like), `None` to skip, or `("cmd_other", args)` to run something else instead |

## The toolkit (`from orion import …`)

| | |
|---|---|
| `say(text)` | show it under the orb **and** say it (what you usually want) |
| `speak(text)` | just say it |
| `speak_while(text, fn, *args)` | say something while `fn` runs, e.g. "Checking, sir." during a web request; returns `fn`'s result |
| `show_card(title, text)` | a simple info card (text, or a list of lines). It stays until you close it; `seconds=` to make it tidy itself away |
| `show_widget(type, data)` / `hide_widget(type)` | the built-in widgets (`weather`, `timer`, `calendar`, `coin`…) |
| `ask_model(prompt)` | a quick one-off answer from the language model |
| `stream_response(...)` | a spoken, streamed model reply (see `chat.py`) |
| `remember_exchange(q, a)` | put a Q&A in the chat history so follow-ups ("what about tomorrow?") make sense |
| `play_sound(name)` | a sound from `sounds/`, e.g. `"error"` |
| `router_context` | the last couple of (you said, Orion said) pairs |
| `AI_MODEL` | the model's name |

Hooks, for skills that need to see every request:

- `@before_request` on `fn(user_input) -> bool`: return True if you dealt with
  it yourself. `memory.py` uses this for "yes" after "Shall I remember that?".
- `@after_request` on `fn(user_input, calls)`: runs after each request.

## Good to know

- **Reload re-reads skill files only.** If you change a helper like
  `timer_control.py`, or `orion.py` itself, restart Orion.
- **Keep heavy work out of the top of the file.** Do it inside the function,
  so loading stays instant.
- **Test without talking:** `python test_brain.py` shows which skill the
  router would pick for anything you type, and `reload` works there too.
- **Keeping the router fast.** While all the descriptions add up to less than
  `ROUTER_FULL_LIST_CHARS` (in `skill_system.py`), the router sees every skill.
  Past that, it only sees the groups that relate to what you said, so a long
  skill list doesn't slow Orion down. Good descriptions and examples help it
  pick the right groups.
## Skills Orion writes himself

If Claude Code is installed, Orion can write new skills (`skill_builder.py`,
`helpers/skill_builder.py`). Ask him ("make a skill that locks my laptop"), or say
yes when he offers after something he couldn't do. Claude Code first says honestly
whether the skill is a good idea, then writes it. Orion checks it, flags anything
risky, and shows you the code. Drafts wait in `skills/_drafts/` (never loaded)
until you say yes. The rules Claude Code follows are in `CLAUDE.md`.
