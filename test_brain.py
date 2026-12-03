"""
ORION — test_brain.py
────────────────────────────────────────────────────────────
Test a model as Orion's brain from the terminal: no microphone,
no UI, no voice. You type, and it shows:

  • which command(s) Orion WOULD run (nothing is actually run)
  • his chat reply, using his real personality prompt
  • how long each step took

Follow-ups work like the real thing ("what about tomorrow").

Usage:
    python test_brain.py                 # uses AI_MODEL from orion.py
    python test_brain.py qwen3.5:4b      # or name a model to try
    python test_brain.py qwen2.5:7b      # …and compare

Type 'quit' to exit, 'reset' to clear the conversation,
'reload' to re-read the skills folder (after editing a skill).
────────────────────────────────────────────────────────────
"""

import sys
import time

import orion                      # Orion's prompts and settings (doesn't start Orion)
import brain                      # routing
import skill_system               # the skills folder
import streaming_control as sc

model = sys.argv[1] if len(sys.argv) > 1 else orion.AI_MODEL
orion.AI_MODEL = brain.AI_MODEL = model
skill_system.load_skills()


def print_reply(text: str):
    print(text, end=" ", flush=True)


# Chat replies print instead of being spoken
sc.init(print_reply, lambda t: None)

GREY, CYAN, GREEN, YELLOW, RESET = "\033[90m", "\033[96m", "\033[92m", "\033[93m", "\033[0m"


def warm_up():
    print(f"{GREY}Loading {model}…{RESET}", end=" ", flush=True)
    t = time.time()
    sc.stream_function_call("what time is it", skill_system.full_prompt(), model=model)
    print(f"{GREY}ready in {time.time() - t:.1f}s{RESET}\n")


def handle(text: str):
    # 1. Fast path — instant, no model
    fast = skill_system.match_fast(text)
    if fast:
        calls, route_time, raw = [fast], 0.0, "(fast path — model not used)"
    else:
        t = time.time()
        context = brain.router_context_text()
        raw = sc.stream_function_call(text, skill_system.router_prompt(text, context),
                                      model=model, context=context)
        route_time = time.time() - t
        calls = brain.vet_calls(brain.parse_calls(raw), text)     # guards, as for real

    print(f"{GREY}router ({route_time:.2f}s): {raw.strip()[:300]}{RESET}")

    if not calls:
        print(f"{YELLOW}  → couldn't read a command — Orion would admit he didn't manage it{RESET}")
        calls = [{"function": "cmd_chat", "args": {"message": text}}]
        routing_failed = True
    else:
        routing_failed = False

    reply_parts = []
    for call in calls:
        fn, args = call["function"], call.get("args", {})
        if fn == "cmd_chat":
            msg = args.get("message", "")
            if len(calls) == 1 or not brain.words_from_user(msg, text):
                msg = text
            note = (orion.ROUTING_FAILED_NOTE if routing_failed
                    else orion.OTHER_PARTS_DONE_NOTE if len(calls) > 1 else "")
            print(f"{CYAN}  → cmd_chat{RESET}\n{GREEN}Orion:{RESET} ", end="", flush=True)
            t = time.time()
            reply = sc.stream_response(prompt=msg, system=orion.chat_system_prompt(msg) + note,
                                       model=model, show_ui=False)
            print(f"\n{GREY}(chat {time.time() - t:.2f}s){RESET}")
            reply_parts.append(reply)
        else:
            print(f"{CYAN}  → would run {fn}({args}){RESET}")
            reply_parts.append(f"(ran {fn})")

    orion.router_context.append((text, " ".join(reply_parts)[:300]))


def main_loop():
    print(f"\n{CYAN}ORION brain test — model: {model}{RESET}")
    print(f"{GREY}Type like you'd speak. 'reset' clears the conversation, 'quit' exits.{RESET}\n")
    warm_up()
    while True:
        try:
            text = input(f"{YELLOW}You:{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not text:
            continue
        if text.lower() in ("quit", "exit"):
            break
        if text.lower() == "reset":
            orion.router_context.clear()
            sc.clear_history()
            print(f"{GREY}(conversation cleared){RESET}\n")
            continue
        if text.lower() == "reload":
            skill_system.load_skills()
            print()
            continue
        handle(text)
        print()


if __name__ == "__main__":
    main_loop()
