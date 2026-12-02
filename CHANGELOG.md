# Orion changelog

Version numbers: **major.minor.patch**
- patch (2.1.0 → 2.1.1) — bug fixes only
- minor (2.1 → 2.2) — new features
- major (2 → 3) — a big rework (and a good moment for MK3)

Set `VERSION` near the top of `main.py` — the UI picks it up.

## 2.1.0
- **Backup voice** — if Edge TTS fails, Orion switches to an offline Piper voice and says so; switches back when it returns.
- **Offline ear** — if Google speech recognition fails, NVIDIA Parakeet takes over on the CPU.
- **Overlapped speech** — the next sentence's audio is made while the current one plays (no gaps).
- **Long-term memory** — `memory/profile.md` and `memory/notes.md`; "remember that…", "forget that", "what do you know about me", "Shall I remember that?", Memory widget.
- No longer forgets the conversation when going to sleep.
- Fixes: quick replies use the backup voice in backup mode; Orion no longer hears his own announcements; to-dos only when asked; "add that to my to-do list"; "this year" in calendar dates; "open it back up" reopens widgets.

## 2.0.0
- Fast path, calculator, timers, calendar, weather, now playing, stop key, speaking state and the rest of MK2.