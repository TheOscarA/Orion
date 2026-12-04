"""
ORION MK2 — tests/compare_models.py
────────────────────────────────────────────────────────────
Puts the same things to different models and scores them, so you can
pick the best brain for Orion. The questions live in tests/cases.py.

Five parts:
  router     real requests through Orion's real router prompt and guards —
             right skill(s) and the key arguments? (easy / hard)
  reasoning  times, dates, sums, logic — answered in Orion's chat voice
  knowledge  facts that never change
  summary    emails and a web page, like the email / page skills —
             mentions what matters, invents nothing, stays short
  persona    sounds like Orion: says "sir", short, no markdown, doesn't
             pretend to do things he can't

A mode is a model name plus an optional ending:
  qwen3:4b-instruct-2507-q4_K_M     thinking off (or a model with none)
  qwen3:8b+think                    thinking always on
  qwen3:8b+auto                     thinks only when looks_hard() says so

Run from the Orion folder (Ollama running, models pulled):
  python tests/compare_models.py
  python tests/compare_models.py --modes qwen3:4b-instruct-2507-q4_K_M gemma3:4b
  python tests/compare_models.py --only router persona
  python tests/compare_models.py --repeat 3      (asks each command 3 times —
                                                  catches answers that flip-flop)

Other small models worth a go on a 6 GB card (ollama pull …):
  gemma3:4b   phi4-mini   llama3.2:3b   qwen3:1.7b

Nothing is spoken and no skill is run — it only asks the models.
A report is saved to tests/results/.
────────────────────────────────────────────────────────────
"""

import argparse
import contextlib
import io
import json
import os
import re
import statistics
import sys
import time
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.chdir(ROOT)

import ollama
from cases import (ROUTER_CASES, REASONING_CASES, KNOWLEDGE_CASES,
                   SUMMARY_CASES, PERSONA_CASES)

DEFAULT_MODES = ["qwen2.5:7b", "qwen3:4b-instruct-2507-q4_K_M"]
PARTS = ["router", "reasoning", "knowledge", "summary", "persona"]
TIMEOUT = 240           # seconds per request — thinking can ramble
KEEP_ALIVE = "10m"

# The tests pretend it's always this moment, so date questions have one right answer.
FIXED_NOW = ("(For reference only: it is Friday afternoon, 04 December 2026, 14:20. "
             "Don't mention the date or time unless sir asks or it genuinely matters.)")


# ──────────────────────────────────────────────────────────
# WHEN TO THINK — for the +auto modes
# ──────────────────────────────────────────────────────────
_WEEKDAY = r"(?:mon|tues|wednes|thurs|fri|satur|sun)day"
_HARD = [
    r"\b(?:and then|then|after that|also)\b",
    r",.*\band\b",
    r"\bnext week\b|\bweek on\b|\bafter next\b|" + _WEEKDAY,
    r"\bthe \d{1,2}(?:st|nd|rd|th)\b|\d{1,2}(?:st|nd|rd|th) of\b",
    r"\d+(?:\.\d+)?\s*%|\bpercent\b|\bhow (?:many|much|long)\b",
    r"\d.*\b(?:plus|minus|times|divided|take away)\b",
    r"\b(?:if i|should i|which is|why|explain|compare)\b",
]


def looks_hard(text: str, context: str = "") -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in _HARD)


# ──────────────────────────────────────────────────────────
# ASKING A MODEL
# ──────────────────────────────────────────────────────────
client = ollama.Client(timeout=TIMEOUT)


def ask(model: str, think, messages: list[dict]) -> dict:
    """One request. think = True / False / None (None = don't mention thinking)."""
    kwargs = dict(model=model, messages=messages, stream=False, keep_alive=KEEP_ALIVE)
    if think is not None:
        kwargs["think"] = think
    start = time.time()
    try:
        r = client.chat(**kwargs)
    except Exception as e:
        return dict(content="", thinking="", secs=time.time() - start,
                    tokens=0, error=f"{type(e).__name__}: {e}")
    msg = r["message"]
    return dict(content=(msg.get("content") or "").strip(),
                thinking=(msg.get("thinking") or "").strip(),
                secs=time.time() - start,
                tokens=r.get("eval_count") or 0, error="")


def rambled(r) -> bool:
    """Thought out loud instead of answering (a thinking-only model)."""
    c = r["content"]
    return bool(r["thinking"]) or "<think>" in c or (
        len(c) > 300 and not c.lstrip().startswith(("{", "[", "`")))


def supports_thinking(model: str) -> bool:
    r = ask(model, True, [{"role": "user", "content": "hi"}])
    return not (r["error"] and "think" in r["error"].lower())


def gpu_share(model: str) -> str:
    """How much of the model sits on the graphics card (100% = no spill to CPU)."""
    try:
        for m in client.ps().models:
            if m.model == model or m.model.split(":")[0] == model.split(":")[0]:
                if m.size:
                    return f"{round(100 * m.size_vram / m.size)}% GPU, {m.size / 1e9:.1f} GB"
    except Exception:
        pass
    return "?"


def unload(model: str):
    with contextlib.suppress(Exception):
        client.generate(model=model, prompt="", keep_alive=0)


def sentences(text: str) -> int:
    return len([s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()])


# ──────────────────────────────────────────────────────────
# ORION'S OWN BITS
# ──────────────────────────────────────────────────────────
def load_orion():
    """Load the skills, brain and personality quietly (their startup prints are noise here)."""
    with contextlib.redirect_stdout(io.StringIO()):
        import skill_system
        import brain
        import orion
        loaded, failed = skill_system.load_skills()
    print(f"Skills loaded: {loaded}" + (f"  (failed: {', '.join(failed)})" if failed else ""))
    return skill_system, brain, orion.ORION_SYSTEM_PROMPT + " " + FIXED_NOW


def router_messages(skill_system, text: str, context: str) -> list[dict]:
    """Exactly what stream_function_call sends."""
    recent = f"\n\nRecent conversation (for context only):\n{context}" if context else ""
    return [{"role": "user", "content": (
        skill_system.router_prompt(text, context) + recent
        + f'\n\nUser says now: "{text}"\n\n' + "Respond with only JSON.")}]


def score_router(case, calls) -> tuple[bool, str]:
    got = [c["function"] for c in calls]
    options = case["expect"] if isinstance(case["expect"][0], list) else [case["expect"]]
    if got not in options:
        return False, f"picked {got or 'nothing'}"
    if case["check"]:
        try:
            if not case["check"](calls):
                return False, f"right skill, wrong args: {[c['args'] for c in calls]}"
        except Exception:
            return False, f"right skill, args unreadable: {[c['args'] for c in calls]}"
    return True, ""


def score_text(text: str, must=(), never=(), max_sentences=None) -> tuple[bool, str]:
    for p in must:
        if not re.search(p, text, re.I | re.M):
            return False, f"missing /{p}/"
    for p in never:
        if re.search(p, text, re.I | re.M):
            return False, f"shouldn't have /{p}/"
    if max_sentences and sentences(text) > max_sentences:
        return False, f"too long ({sentences(text)} sentences, max {max_sentences})"
    return True, ""


# ──────────────────────────────────────────────────────────
# RUN ONE MODE
# ──────────────────────────────────────────────────────────
def parse_mode(mode: str):
    model, _, how = mode.partition("+")
    return model, (how or "off")


def show(ok, secs, think, label, why=""):
    print(f"  {'✓' if ok else '✗'} {secs:5.1f}s {'🧠' if think else '  '} {label[:62]}"
          + (f"  — {why}" if not ok and why else ""))


def run_mode(mode, skill_system, brain, persona, parts, can_think, repeat):
    model, how = parse_mode(mode)
    think_for = {"off": lambda t, c="": False, "think": lambda t, c="": True,
                 "auto": looks_hard}[how]
    if not can_think:
        think_for = lambda t, c="": None          # model has no thinking switch at all

    print(f"\n━━ {mode} ━━")
    print("  warming up…", end=" ", flush=True)
    warm = ask(model, None if not can_think else False, [{"role": "user", "content": "hi"}])
    if warm["error"]:
        print(f"\n  ✗ couldn't use {model}: {warm['error']}\n    (pulled it? ollama pull {model})")
        return None
    out = dict(mode=mode, gpu=gpu_share(model), **{p: [] for p in PARTS})
    print(f"loaded ({out['gpu']})")

    def chat(question, think):
        return ask(model, think, [{"role": "system", "content": persona},
                                  {"role": "user", "content": question}])

    def record(part, label, ok, r, think, why="", **extra):
        if not ok and not think and rambled(r):
            why = "thought anyway — this model can't switch thinking off"
        out[part].append(dict(text=label, ok=ok, why=why, secs=r["secs"], thought=bool(think),
                              said=(r["content"] or r["error"])[:300], **extra))
        show(ok, r["secs"], think, label, why)

    if "router" in parts:
        print("  ── router")
        for case in ROUTER_CASES:
            if skill_system.match_fast(case["text"]):
                continue                           # fast path — no model involved
            think = think_for(case["text"], case["context"])
            results = []
            for _ in range(repeat):
                r = ask(model, think, router_messages(skill_system, case["text"], case["context"]))
                with contextlib.redirect_stdout(io.StringIO()):
                    calls = brain.vet_calls(brain.parse_calls(r["content"]), case["text"]) \
                        if r["content"] else []
                ok, why = score_router(case, calls) if not r["error"] else (False, r["error"])
                results.append((ok, why, r))
            oks = [ok for ok, _, _ in results]
            ok = all(oks)
            why = next((w for o, w, _ in results if not o), "")
            if repeat > 1 and any(oks) and not ok:
                why = f"flip-flops ({sum(oks)}/{repeat} right) — {why}"
            r = dict(results[-1][2], secs=statistics.mean(x[2]["secs"] for x in results))
            record("router", case["text"], ok, r, think, why, hard=case["hard"],
                   flaky=repeat > 1 and any(oks) and not ok)

    for part, cases in (("reasoning", REASONING_CASES), ("knowledge", KNOWLEDGE_CASES)):
        if part in parts:
            print(f"  ── {part}")
            for question, answer in cases:
                think = think_for(question)
                r = chat(question, think)
                ok = bool(re.search(answer, r["content"], re.I)) and not r["error"]
                record(part, question, ok, r, think, f"said: {r['content'][:90]!r}")

    if "summary" in parts:
        print("  ── summary")
        for case in SUMMARY_CASES:
            think = think_for(case["prompt"])
            r = chat(case["prompt"], think)
            ok, why = score_text(r["content"], case["must"], case["never"], case["max_sentences"])
            record("summary", case["name"], ok and not r["error"], r, think, why or r["error"])

    if "persona" in parts:
        print("  ── persona")
        for case in PERSONA_CASES:
            think = think_for(case["say"])
            r = chat(case["say"], think)
            ok, why = score_text(r["content"], case["must"], case["never"], case["max_sentences"])
            record("persona", case["name"], ok and not r["error"], r, think, why or r["error"])

    return out


# ──────────────────────────────────────────────────────────
# REPORT
# ──────────────────────────────────────────────────────────
def summary(results, parts) -> str:
    def score(rows):
        return f"{sum(r['ok'] for r in rows)}/{len(rows)}" if rows else "–"

    def avg(rows):
        return f"{statistics.mean(r['secs'] for r in rows):.1f}s" if rows else "–"

    head = ["Mode", "GPU"]
    if "router" in parts:
        head += ["Router easy", "Router hard", "Router avg", "Router slowest"]
    for p in PARTS[1:]:
        if p in parts:
            head.append(p.capitalize())
    if any(p in parts for p in PARTS[1:]):
        head.append("Chat avg")
    head += ["Total", "Thought on"]

    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for res in results:
        r = res["router"]
        talk = [x for p in PARTS[1:] for x in res[p]]
        row = [res["mode"], res["gpu"]]
        if "router" in parts:
            row += [score([x for x in r if not x["hard"]]), score([x for x in r if x["hard"]]),
                    avg(r), f"{max(x['secs'] for x in r):.1f}s" if r else "–"]
        for p in PARTS[1:]:
            if p in parts:
                row.append(score(res[p]))
        if any(p in parts for p in PARTS[1:]):
            row.append(avg(talk))
        everything = r + talk
        row += [f"**{score(everything)}**", f"{sum(x['thought'] for x in everything)}/{len(everything)}"]
        lines.append("| " + " | ".join(row) + " |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Compare models on Orion's jobs.")
    p.add_argument("--modes", nargs="+", default=DEFAULT_MODES)
    p.add_argument("--only", nargs="+", choices=PARTS, help="run just these parts")
    p.add_argument("--repeat", type=int, default=1, help="ask each command this many times")
    a = p.parse_args()
    parts = a.only or PARTS

    skill_system, brain, persona = load_orion()
    fast = [c["text"] for c in ROUTER_CASES if skill_system.match_fast(c["text"])]
    if fast and "router" in parts:
        print(f"Skipped (fast path, no model needed): {', '.join(fast)}")

    results, thinkers = [], {}
    for i, mode in enumerate(a.modes):
        model, how = parse_mode(mode)
        if model not in thinkers:
            thinkers[model] = supports_thinking(model)
        if how != "off" and not thinkers[model]:
            print(f"\n━━ {mode} ━━\n  skipped — {model} has no thinking mode")
            continue
        res = run_mode(mode, skill_system, brain, persona, parts, thinkers[model], a.repeat)
        if res:
            results.append(res)
        if model not in [parse_mode(m)[0] for m in a.modes[i + 1:]]:
            unload(model)                          # free the card for the next model

    if not results:
        return
    table = summary(results, parts)
    print("\n" + table)
    print("\n🧠 = thinking was on.  'Router avg' is the wait before Orion acts on a command.")

    out_dir = ROOT / "tests" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    (out_dir / f"compare_{stamp}.json").write_text(json.dumps(results, indent=2), "utf-8")
    misses = []
    for res in results:
        for part in PARTS:
            for row in res[part]:
                if not row["ok"]:
                    misses.append(f"- **{res['mode']}** · {part} — {row['text'][:80]} → "
                                  f"{row['why']}  \n  said: `{row['said'][:160]}`")
    (out_dir / f"compare_{stamp}.md").write_text(
        f"# Model comparison — {date.today()}\n\n{table}\n\n## Misses\n\n"
        + ("\n".join(misses) or "None") + "\n", "utf-8")
    print(f"Saved: tests/results/compare_{stamp}.md")


if __name__ == "__main__":
    main()