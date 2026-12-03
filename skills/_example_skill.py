"""
A template for a new skill. Files starting with "_" aren't loaded, so this
one is ignored until you copy it to a new name (e.g. dice.py).

Then say "reload skills" — no restart needed. Full guide: skills/README.md
"""
import random

from orion import skill, say, show_card


@skill(
    group="misc",
    description="""
        Roll a dice and say the number. sides = how many sides (default 6).
        Do NOT use for coin flips — that's cmd_flip_coin.
    """,
    examples=["roll a dice", "roll a 20 sided dice"],
    fast=[
        r"roll (?:a |the )?(?:dice|die)",                       # "roll a dice" → 6 sides
        (r"roll (?:a |an )?(?P<n>\d+)[ -]sided (?:dice|die)",   # "roll a 20 sided dice"
         lambda m: {"sides": int(m.group("n"))}),
    ],
)
def cmd_roll_dice(sides: int = 6):
    n = random.randint(1, max(2, int(sides)))
    show_card("Dice", f"Rolled a {n} (d{sides})")
    say(f"It's a {n}, sir.")
