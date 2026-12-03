"""Calculator and coin flip."""
import random
import re

from orion import skill, say, show_widget, remember_exchange
from helpers.fast_path import calculate, format_number

# ── Maths (exact, no model) ───────────────────────────────
_NUM = r"(-?\d+(?:\.\d+)?)"
_OPS = {"plus": "+", "add": "+", "minus": "-", "take away": "-", "times": "*",
        "multiplied by": "*", "x": "*", "divided by": "/", "over": "/", "to the power of": "**"}
_OP_WORDS = "|".join(sorted(map(re.escape, _OPS), key=len, reverse=True))

_NUMBER_SAID = re.compile(
    r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"twenty|thirty|forty|fifty|hundred|thousand|million|half|quarter|dozen)\b")
_HAS_OPERATOR = re.compile(r"[-+*/%^]")


def _genuine_sum(args: dict, said: str):
    """
    The calculator only runs a real sum on numbers you said. Otherwise the
    model has usually written its own (possibly wrong) answer as the
    "expression" — e.g. "how many ml in a pint" -> "200.0" — so let chat answer.
    """
    expr = str(args.get("expression", ""))
    if _NUMBER_SAID.search(said) and _HAS_OPERATOR.search(expr.lstrip("-")):
        return args
    print(f"[Dispatch] Not a real sum ({expr!r}) — answering in chat")
    return ("cmd_chat", {"message": said})


@skill(group="misc", description="""
    Arithmetic or percentages on numbers the user says. Write it as a Python
    expression — never work out the answer yourself. Unit conversions and
    facts ("how many ml in a pint") are cmd_chat, not this.
    e.g. "what's 17% of 240" -> {"expression": "17/100*240"},
         "what is 25 times 4" -> {"expression": "25*4"},
         "square root of 81" -> {"expression": "81**0.5"}
    """, check=_genuine_sum, fast=[
        (rf"(?:what(?:'s| is)? )?{_NUM} ?(?:%|percent) of {_NUM}",
         lambda m: {"expression": f"{m.group(1)}/100*{m.group(2)}"}),
        (rf"(?:what(?:'s| is)? )?{_NUM} ({_OP_WORDS}) {_NUM}",
         lambda m: {"expression": f"{m.group(1)}{_OPS[m.group(2)]}{m.group(3)}"}),
        (rf"(?:what(?:'s| is)? )?the square root of {_NUM}",
         lambda m: {"expression": f"{m.group(1)}**0.5"}),
    ])
def cmd_calculate(expression: str):
    """Exact arithmetic — small language models get sums wrong."""
    try:
        msg = f"That's {format_number(calculate(expression))}, sir."
    except Exception as e:
        print(f"[Calc] {expression!r}: {e}")
        msg = "I couldn't work that one out, sir."
    say(msg)
    remember_exchange(f"What is {expression}?", msg)


@skill(group="misc", description="""
    Flip a coin — heads or tails. NO arguments.
    ONLY use when explicitly asked to flip a coin. Do NOT use for rock paper scissors or dice.
    """, fast=[r"flip a coin|(?:do a )?coin (?:flip|toss)|heads or tails"])
def cmd_flip_coin():
    result = random.choice(["Heads", "Tails"])
    show_widget("coin", {"result": result})
    say(f"Sir, I got {result}.")
