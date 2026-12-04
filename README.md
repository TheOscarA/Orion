# Orion MK2

Orion is a local voice assistant for Windows, built in Python. It combines a desktop interface, microphone input, text-to-speech, local AI through Ollama, and modular skills for controlling and retrieving information on the PC.

## Features

- Wake-word and continuous microphone listening
- Online speech recognition with an offline backup
- Microsoft Edge text-to-speech with an offline Piper backup
- Local chat and command routing through Ollama
- Text chat mode alongside voice mode
- Timers, to-do lists, calendar events, music, volume, brightness, apps, weather, news, web search, and more
- Read-only Gmail and Google Tasks integration
- Telegram remote control
- Reloadable skills and long-term memory
- Writes and updates his own skills with Claude Code, with checks and your approval
- Calendar search, Claude usage limits, and a log file for every run

## Requirements

- **Python 3.13 only**. Python 3.14 is not supported because dependencies including `pygame` do not support it.
- Windows 10 or Windows 11
- A working microphone and speakers
- Internet access for online speech recognition and Microsoft Edge TTS
- [Ollama](https://ollama.com/) for local AI responses

## Installation

1. Install Python 3.13 and Ollama.

2. Create and activate a virtual environment:

```powershell
py -3.13 -m venv .venv-1
& .\.venv-1\Scripts\Activate.ps1
```

3. Install the Python dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

4. Download Orion's language model:

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

   It fits fully on a 6 GB graphics card. To use a different model, change `AI_MODEL` near the top of `orion.py`.

5. Start Orion:

```powershell
python .\main.py
```

## Usage

Speak a command while Orion is listening. You can also use the chat interface to type requests.

### Wake and sleep

- Wake: `Orion`, `hey Orion`, `wake up`, `are you there`
- Sleep: `go to sleep`, `sleep now`, `goodnight Orion`

While Orion is speaking or thinking, press `|` or use the UI stop control to interrupt it.

### Example requests

- `What time is it?`
- `Set a timer for ten minutes`
- `What's the weather today?`
- `Open Spotify`
- `Set the volume to forty percent`
- `What's on my calendar tomorrow?`
- `Summarise my latest emails`
- `When am I going to the cinema?`
- `Search the web for the latest technology news`
- `How much Claude have I got left?`
- `Make a skill that locks my laptop`

## Optional integrations

### Google Calendar, Tasks, and Gmail

Orion shares one Google sign-in for Calendar, Tasks, and read-only Gmail access.

1. Create a Google Cloud project.
2. Enable the required APIs.
3. Download OAuth credentials as `credentials.json` in the project folder.
4. Start Orion and approve the requested permissions in your browser.

Google credentials and tokens are private and should not be committed.

### Telegram remote control

To control Orion through Telegram:

1. Message `@BotFather` and create a bot.
2. Copy `telegram.example.json` to `telegram.json`.
3. Replace `PASTE_YOUR_BOTFATHER_TOKEN_HERE` with your bot token.
4. Start Orion and message the bot once to pair your account.

`telegram.json` is excluded from Git and should remain private.

### Claude Code: new skills and updates

With [Claude Code](https://claude.com/product/claude-code) installed and logged in with your Claude account, Orion can write new skills and update existing ones:

- `Make a skill that minimises windows`, or say yes when he offers after something he can't do
- `Update the weather skill so it tells me the wind direction`
- `Undo that update`

Claude Code first says honestly whether it's a good idea. It can only read the project; Orion saves drafts in `skills/_drafts/`, checks them (they load, nothing is lost, the router tests still pass), flags anything risky, and shows you the code or the changes. Nothing is added or changed until you say yes. Old versions are kept in `skills/_backup/`. The rules Claude Code follows are in `CLAUDE.md`.

Make sure `ANTHROPIC_API_KEY` is not set, so Claude Code uses your plan rather than a paid API key.

### Claude usage

To see your Claude plan limits ("how much Claude have I got left?"), point Claude Code's status line at Orion in `%USERPROFILE%\.claude\settings.json`:

```json
"statusLine": {
  "type": "command",
  "command": "C:/path/to/Orion/.venv-1/Scripts/python.exe C:/path/to/Orion/helpers/claude_statusline.py"
}
```

The figures update whenever Claude Code is open.

## Project layout

- `main.py` — application startup and the microphone loop
- `orion.py` — model settings, personality, speech, and UI helpers
- `brain.py` — request routing and command dispatch
- `skill_system.py` — skill discovery and loading
- `skills/` — modular command implementations (including the ones Orion wrote himself)
- `helpers/` — Google, Telegram (`phone_link.py`), voice, hearing, memory, the skill builder, logging and other helpers
- `tests/` — the model comparison test and its cases
- `orion_ui.html` — desktop interface
- `CLAUDE.md` — rules Claude Code follows when writing skills
- `memory/` — long-term memory and wishlist, created at runtime
- `logs/` — one log file per run, created at runtime

For details on adding abilities, see [skills/README.md](skills/README.md).

## Development

Compare models on Orion's real jobs (commands, reasoning, knowledge, summaries, personality) without starting the microphone or UI:

```powershell
python .\tests\compare_models.py
python .\tests\compare_models.py --modes qwen3:4b-instruct-2507-q4_K_M gemma3:4b
```

Reports are saved in `tests/results/`. Add cases to `tests/cases.py`, especially requests Orion got wrong.

Say `reload skills` while Orion is running to load new or edited skill files without restarting. Changes to `orion.py`, `brain.py`, `main.py` or anything in `helpers/` require a restart (or say `restart yourself`).

Every run is logged to `logs/`. If something goes wrong, the newest file there has the details, including crash reports.

## Troubleshooting

### Wrong Python version

Make sure Orion runs under Python 3.13:

```powershell
python --version
python -c "import pygame; print(pygame.version.ver)"
```

### Ollama is unavailable

Confirm Ollama is running and that the model is installed:

```powershell
ollama list
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

### Microphone is not detected

- Confirm the microphone is enabled in Windows.
- Select it as the default input device.
- Grant microphone permission to the terminal and application.
- Run Orion from the activated virtual environment.

### No speech audio

- Confirm Edge is installed and a speaker/output device is available.
- Check Windows volume and app audio settings.
- If Edge TTS fails, Orion can switch to the offline backup voice when it is configured.

### Speech recognition is unavailable

Google speech recognition requires internet access. If recognition fails, Orion attempts its offline ear and backup voice integrations.

---

Created by TheOscarA