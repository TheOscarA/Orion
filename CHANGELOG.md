# Orion changelog

Version numbers: **major.minor.patch**
- patch (2.1.0 → 2.1.1) — bug fixes only
- minor (2.1 → 2.2) — new features
- major (2 → 3) — a big rework (and a good moment for MK3)

Set `VERSION` near the top of `orion.py` — the UI picks it up.

## 2.5.0
- **Email (Gmail, read-only)** — "summarise my emails", "any new emails?", "read me the one from Amazon". Main inbox by default ("check my promotions" for the rest). Summaries are written by the local model. Google can't let Orion send, delete or mark anything read. Setup: switch on the Gmail API in your Google Cloud project; Orion asks you to approve "read email" once.
- **One Google login** for calendar, tasks and email (`google_auth.py`). New permissions are noticed and asked for automatically — no deleting token.json.
- **Now Playing stays up** while music plays: appears when music starts (even if you pressed play yourself), updates when the song changes, hides after a minute paused. ✕ it and it stays away until the next song.
- **Checks dates before adding events** — "the 9th" (no month), "9/12" or "next week Wednesday" get "Just to check, sir — Wednesday the 9th of December?". Yes, no, or just say the right date.
- **Wishlist** — things you ask for that Orion can't do yet are noted in `memory/wishlist.md` ("I've added it to my wishlist"). "What's on your wishlist?" reads it.

## 2.4.0
- **Phone link (Telegram)** — message Orion from your phone and he replies there, with formatting. Anything you'd type in chat mode works, and laptop things (music, apps, timers) happen on the laptop, so it's a remote control too. Only your account can use it (the first to message the bot is paired). Messages sent while Orion was off aren't run, just flagged. Setup: `phone_link.py`, `telegram.example.json`.
- **Timer alerts to your phone** while Orion is asleep.
- Phone messages show in the conversation with a 📱 and don't wake Orion.
- Model replies are now kept exactly as written (line breaks, lists) for the phone and chat history.

## 2.3.0
- **Chat mode** — the CHAT button (top right), or "switch to chat mode", swaps the orb for a typed conversation. Typed messages go through the same brain as speech; Orion replies in text, stays silent, and can write a bit more than when speaking. Speak to him and he answers out loud as usual — both show in the same conversation, spoken replies marked SPOKEN. "Back to the workspace" or the WORKSPACE button switches back.
- Typed replies stream in word by word; spoken ones still arrive a sentence at a time.
- **Markdown in chat** — typed replies can use bold, lists, code blocks and links, shown properly; links open in your browser. Spoken replies never read the symbols out.
- Typing while Orion is asleep wakes him quietly.
- Spoken and typed requests take turns, so they can't talk over each other.
- **Move widgets** — drag any widget by its title bar; it reopens where you left it. Double-click the title bar to send it back. Chat/workspace and widget spots are kept in `ui_settings.json`.
- **Answers from the web** (`skills/web_answer.py`) — questions about current things ("who's the fastest man alive", "look up the Villa score") are searched on DuckDuckGo and answered, instead of opening a Google tab.
- **Read a web page** (`skills/webpage.py`) — paste a link ("summarise https://…", or ask a question about it) and Orion reads the page and answers.
- **To-do panel buttons actually work** — ✕ deletes the task from Google Tasks (it only hid it before, so tasks came back), ADD adds it for real, and clicking ◆ marks a task done. Panel clicks match the exact task, so ✕ on "buy milk" can't delete "buy milk and eggs".
- Removed `search_control.py` — it had been overwritten with an old copy of `streaming_control.py`, so web answers never worked.

## 2.2.0
- **Skills folder** — every command now lives in `skills/`, one file per group. Adding an ability is one new file; no editing main.py. Guide: `skills/README.md`, template: `skills/_example_skill.py`.
- **"Reload skills"** — picks up new or edited skills while Orion is running. A broken file is skipped and named; the rest keep working.
- **Router stays fast as skills grow** — past a size limit, the router only sees the skill groups that relate to what you said.
- **Info card widget** — `show_card(title, text)` lets any skill show something on screen without touching the HTML.
- main.py split up: `orion.py` (settings, speaking, UI), `brain.py` (routing), `skill_system.py` (loading skills). main.py is now just the microphone loop and startup.
- Version and personality settings moved to `orion.py`.

## 2.1.0
- **Backup voice** — if Edge TTS fails, Orion switches to an offline Piper voice and says so; switches back when it returns.
- **Offline ear** — if Google speech recognition fails, NVIDIA Parakeet takes over on the CPU.
- **Overlapped speech** — the next sentence's audio is made while the current one plays (no gaps).
- **Long-term memory** — `memory/profile.md` and `memory/notes.md`; "remember that…", "forget that", "what do you know about me", "Shall I remember that?", Memory widget.
- No longer forgets the conversation when going to sleep.
- Fixes: quick replies use the backup voice in backup mode; Orion no longer hears his own announcements; to-dos only when asked; "add that to my to-do list"; "this year" in calendar dates; "open it back up" reopens widgets.

## 2.0.0
- Fast path, calculator, timers, calendar, weather, now playing, stop key, speaking state and the rest of MK2.