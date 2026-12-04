# Orion changelog

Version numbers: **major.minor.patch**
- patch (2.1.0 → 2.1.1) — bug fixes only
- minor (2.1 → 2.2) — new features
- major (2 → 3) — a big rework (and a good moment for MK3)

Set `VERSION` near the top of `orion.py` — the UI picks it up.

## 2.7.0
- **Orion grows his own skills (Claude Code)**: "make a skill that locks my laptop", or say yes when he offers after something he couldn't do. Claude Code (on your Claude plan, never an API key) first gives an honest verdict: build it, update an existing skill instead, or don't (bad idea, or already covered). It only *reads* the project; Orion saves the draft in `skills/_drafts/` (never loaded) and checks it: valid Python, loads as a skill, no clash with existing skills, and the router actually picks it. Problems go back to Claude Code to fix. Anything risky is flagged in plain words (internet, writing or deleting files, running programs, installs). You see the summary, the flags and the full code on a card (in chat as a code block, on Telegram as an attached file). "Yes" adds it, "no" bins it, "change it so…" sends it back. Rules for Claude Code: `CLAUDE.md`.
- **Updating existing skills**: "update the weather skill so it tells me the wind direction". Claude Code finds the right file; you see only what changes (new lines lit up, removed lines faded). Every skill in the file must survive, it must still load, and the related router tests (`tests/cases.py` plus the skill's examples) must pass before and after. The old version is backed up in `skills/_backup/`; "undo that update" puts it back. `skill_builder.py` itself is off limits.
- **Skills Orion wrote himself so far**: lock the laptop, restart himself, quit and unload the model from VRAM (for gaming), like the song on Spotify.
- **New brain: qwen3:4b-instruct** (`AI_MODEL` in `orion.py`). Commands are right more often (44/47 against 43/47) and twice as fast (0.7 s against 1.5 s), and it fits fully on a 6 GB graphics card. No thinking model: always thinking was right more often but took about 21 s per command.
- **Model comparison test**: `python tests/compare_models.py` puts the same ~90 checks to any models (commands, reasoning, general knowledge, summaries, personality) and saves a report in `tests/results/`. Add your own cases in `tests/cases.py`.
- **Calendar search**: "when am I going to the cinema?", "is the dentist on my calendar?". Searches the next year, not just one day.
- **Claude usage**: "how much Claude have I got left?" gives your 5-hour and weekly limits on a card. Needs Claude Code's status line set to `helpers/claude_statusline.py`.
- **Every skill gets its own card**: inbox, wishlist, Claude usage and new-skill cards can be open together; asking again updates the card where it is.
- **Honest opinions**: Orion tells you plainly when an idea is bad, says why, and suggests something better, instead of agreeing by default.
- **Log files**: every run is written to `logs/` (timestamped, last 15 runs kept), including crash reports. On startup Orion says if the last run crashed.
- **Half-heard sentences**: while waiting for the rest of a sentence he shows what he's heard so far; if it still ends on "and / the / my…" he asks you to say it again instead of acting on half.
- **From the phone, searches answer in text** instead of opening Google or YouTube on the laptop where you can't see them.
- Telegram shows "typing…" until the reply arrives, and can send files.
- Fixes: Orion no longer hears his own announcements (a timer or a new skill) through the mic; Now Playing no longer triggers "Windows fatal exception 0x8001010e" (Windows' media controls are asked from one thread); a single sentence Edge can't voice no longer drops to the backup voice for 3 minutes; *italic* markers aren't read out; skill names without `cmd_` are accepted from the router.

## 2.6.0
- Tidied up the files and arranged them all neatly into files
- Screenshot can be sent to telegram 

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