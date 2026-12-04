"""
ORION MK2 — helpers/claude_statusline.py
────────────────────────────────────────────────────────────
Claude Code's status line. Claude Code runs this every time it redraws and
hands it a little JSON report on stdin — including how much of your Claude
plan you've used (the 5-hour and weekly limits, shared with claude.ai chats).

This script:
  1. saves those numbers to claude_usage.json in the Orion folder, so Orion
     can tell you ("how much Claude have I got left?")
  2. prints a short line Claude Code shows at the bottom of its window,
     e.g.  Opus · 5h 23% · week 41%

Standard library only, so any Python can run it. Set up once in
%USERPROFILE%\\.claude\\settings.json:

  "statusLine": {
    "type": "command",
    "command": "C:/Users/oscar/OneDrive/Documents/Code/Orion/.venv-1/Scripts/python.exe C:/Users/oscar/OneDrive/Documents/Code/Orion/helpers/claude_statusline.py"
  }
────────────────────────────────────────────────────────────
"""
import json
import sys
import time
from pathlib import Path

USAGE_FILE = Path(__file__).resolve().parent.parent / "claude_usage.json"


def _window(w) -> dict | None:
    if not isinstance(w, dict) or w.get("used_percentage") is None:
        return None
    return {"pct": float(w["used_percentage"]), "resets_at": w.get("resets_at")}


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except Exception:
        data = {}

    limits = data.get("rate_limits") or {}
    five, week = _window(limits.get("five_hour")), _window(limits.get("seven_day"))

    # The numbers only arrive after Claude Code's first reply in a session —
    # until then keep whatever was saved last time.
    if five or week:
        try:
            old = json.loads(USAGE_FILE.read_text("utf-8")) if USAGE_FILE.exists() else {}
        except Exception:
            old = {}
        saved = {"five_hour": five or old.get("five_hour"),
                 "seven_day": week or old.get("seven_day"),
                 "updated": time.time()}
        try:
            tmp = USAGE_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(saved), "utf-8")
            tmp.replace(USAGE_FILE)           # Orion never reads a half-written file
        except Exception:
            pass

    parts = [str((data.get("model") or {}).get("display_name") or "Claude")]
    if five:
        parts.append(f"5h {five['pct']:.0f}%")
    if week:
        parts.append(f"week {week['pct']:.0f}%")
    print(" · ".join(parts))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Claude")                       # never break Claude Code's window
