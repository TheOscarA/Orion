"""
ORION MK2 — phone_link.py
────────────────────────────────────────────────────────────
Talk to Orion from your phone through a Telegram bot.

  • Message the bot anything you'd type in chat mode — "set a 10 minute
    timer", "what's on my calendar", "summarise https://…" — and Orion
    replies in Telegram. Things that happen on the laptop (music, apps,
    timers) happen there, so it doubles as a remote control.
  • When Orion is asleep, timers going off message your phone too.
  • Only YOU can use it: the first person to message the bot is paired
    and everyone else is ignored.

Setup (once):
  1. In Telegram, message @BotFather, send /newbot, pick a name and a
     username ending in "bot". It gives you a token.
  2. Copy telegram.example.json to telegram.json and paste the token in.
  3. Start Orion and send your bot a message ("hi"). That pairs your
     account — Orion saves your chat ID in telegram.json.

telegram.json is in .gitignore — never commit it; the token controls the bot.
To re-pair (new phone number / account), set "chat_id" back to null.

No extra packages: it talks to Telegram's web API with `requests`.
────────────────────────────────────────────────────────────
"""

import html
import json
import re
import time
from pathlib import Path
from threading import Event, Thread

import requests

CONFIG_FILE = Path(__file__).resolve().parent.parent / "telegram.json"
API = "https://api.telegram.org/bot{token}/{method}"

STALE_AFTER  = 120      # seconds — messages older than this (sent while Orion was off) aren't run
POLL_TIMEOUT = 25       # long polling: Telegram holds the request open until a message arrives
MAX_LEN      = 4000     # Telegram's limit is 4096 characters per message

_config: dict = {}
_handler = None          # fn(text) -> reply text   (set by start())


# ──────────────────────────────────────────────────────────
# CONFIG
# ──────────────────────────────────────────────────────────
def _load() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as e:
        print(f"[Phone] telegram.json isn't valid JSON: {e}")
        return {}


def _save():
    CONFIG_FILE.write_text(json.dumps(_config, indent=2), encoding="utf-8")


def enabled() -> bool:
    return bool(_config.get("token")) and "PASTE" not in _config.get("token", "")


def paired() -> bool:
    return enabled() and bool(_config.get("chat_id"))


# ──────────────────────────────────────────────────────────
# TELEGRAM API
# ──────────────────────────────────────────────────────────
def _call(method: str, timeout: float = 15, **params):
    r = requests.post(API.format(token=_config["token"], method=method),
                      json=params, timeout=timeout)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"{method}: {data.get('description', r.status_code)}")
    return data["result"]


def _to_telegram_html(text: str) -> str:
    """Orion's markdown → the small set of HTML Telegram understands."""
    blocks = []
    def keep_code(m):                       # protect code blocks from the other rules
        blocks.append(f"<pre>{html.escape(m.group(1).strip(chr(10)))}</pre>")
        return f"\x00{len(blocks) - 1}\x00"
    text = re.sub(r"```[^\n]*\n?(.*?)```", keep_code, text, flags=re.S)
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*|__([^_\n]+)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = re.sub(r"(^|[\s(])\*([^*\s](?:[^*\n]*[^*\s])?)\*(?=[\s).,!?:;]|$)", r"\1<i>\2</i>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', text)
    text = re.sub(r"^#{1,6}\s+(.*)$", r"<b>\1</b>", text, flags=re.M)
    text = re.sub(r"^(\s*)[-*]\s+", r"\1• ", text, flags=re.M)
    return re.sub(r"\x00(\d+)\x00", lambda m: blocks[int(m.group(1))], text)


def _chunks(text: str):
    """Split long replies at paragraph / line breaks to fit Telegram's limit."""
    while len(text) > MAX_LEN:
        cut = text.rfind("\n\n", 0, MAX_LEN)
        cut = cut if cut > MAX_LEN // 2 else text.rfind("\n", 0, MAX_LEN)
        cut = cut if cut > MAX_LEN // 2 else MAX_LEN
        yield text[:cut]
        text = text[cut:].lstrip()
    if text.strip():
        yield text


def send(text: str, chat_id=None) -> bool:
    """Message your phone. Returns False if the phone link isn't set up or it failed."""
    chat_id = chat_id or _config.get("chat_id")
    if not (enabled() and chat_id and text and text.strip()):
        return False
    try:
        for part in _chunks(text.strip()):
            try:
                _call("sendMessage", chat_id=chat_id, text=_to_telegram_html(part),
                      parse_mode="HTML", disable_web_page_preview=True)
            except RuntimeError:            # formatting Telegram didn't like — send it plain
                _call("sendMessage", chat_id=chat_id, text=part, disable_web_page_preview=True)
        return True
    except Exception as e:
        print(f"[Phone] Couldn't send: {type(e).__name__}: {e}")
        return False


def send_photo(path, caption: str = "") -> bool:
    """Send a picture to your phone. Returns False if the phone link isn't set up or it failed."""
    chat_id = _config.get("chat_id")
    if not (enabled() and chat_id):
        return False
    try:
        with open(path, "rb") as f:
            r = requests.post(API.format(token=_config["token"], method="sendPhoto"),
                              data={"chat_id": chat_id, "caption": caption[:1000]},
                              files={"photo": f}, timeout=60)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", r.status_code))
        return True
    except Exception as e:
        print(f"[Phone] Couldn't send photo: {type(e).__name__}: {e}")
        return False


def send_document(path, caption: str = "") -> bool:
    """Send a file (e.g. a new skill's .py) to your phone."""
    chat_id = _config.get("chat_id")
    if not (enabled() and chat_id):
        return False
    try:
        with open(path, "rb") as f:
            r = requests.post(API.format(token=_config["token"], method="sendDocument"),
                              data={"chat_id": chat_id, "caption": caption[:1000]},
                              files={"document": f}, timeout=60)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(data.get("description", r.status_code))
        return True
    except Exception as e:
        print(f"[Phone] Couldn't send file: {type(e).__name__}: {e}")
        return False


TYPING_EVERY = 4     # seconds — Telegram only shows "typing…" for ~5 s per signal


def _typing(chat_id):
    try:
        _call("sendChatAction", chat_id=chat_id, action="typing", timeout=5)
    except Exception:
        pass


def _keep_typing(chat_id, done: Event):
    """Show "typing…" until the reply is ready (long jobs like email or web searches)."""
    while not done.is_set():
        _typing(chat_id)
        done.wait(TYPING_EVERY)


# ──────────────────────────────────────────────────────────
# RECEIVING
# ──────────────────────────────────────────────────────────
def _handle(msg: dict):
    chat = msg.get("chat", {})
    chat_id, who = chat.get("id"), msg.get("from", {}).get("first_name", "someone")
    text = (msg.get("text") or "").strip()

    if not _config.get("chat_id"):                    # first message pairs your account
        _config["chat_id"] = chat_id
        _save()
        print(f"[Phone] Paired with {who} (chat {chat_id}).")
        send("Paired, sir. You can message me here whenever you like — "
             "anything you'd type in chat mode works.", chat_id)
        return
    if chat_id != _config["chat_id"]:
        print(f"[Phone] Ignored a message from {who} (not your account).")
        return
    if not text:
        send("I can only read text for now, sir.")
        return
    if text in ("/start", "/help"):
        send("I'm here, sir. Message me like you'd type in chat mode — "
             "\"set a 10 minute timer\", \"what's on my calendar\", \"summarise https://…\".")
        return
    if time.time() - msg.get("date", time.time()) > STALE_AFTER:
        send(f"I was offline when you sent \"{text[:60]}\", sir, so I've not done it. "
             "Send it again if it still stands.")
        return

    print(f"[Phone] {text!r}")
    done = Event()
    Thread(target=_keep_typing, args=(chat_id, done), daemon=True).start()
    try:
        reply = _handler(text) if _handler else ""
    except Exception as e:
        print(f"[Phone] Error handling message: {type(e).__name__}: {e}")
        reply = "Something went wrong on my end with that, sir."
    finally:
        done.set()                                     # stop "typing…" before the reply lands
    send(reply or "Done, sir.")


def _poll():
    offset, failing_since = None, None
    while True:
        try:
            updates = _get_updates(offset)      # waits up to POLL_TIMEOUT for a message
            if failing_since:
                print("[Phone] Connection back.")
                failing_since = None
            for u in updates:
                offset = u["update_id"] + 1
                if "message" in u:
                    Thread(target=_handle, args=(u["message"],), daemon=True).start()
        except Exception as e:
            if failing_since is None:
                failing_since = time.time()
                print(f"[Phone] Can't reach Telegram ({type(e).__name__}) — will keep trying.")
            if "Unauthorized" in str(e) or "Not Found" in str(e):
                print("[Phone] Telegram says the token is wrong — check telegram.json. Phone link off.")
                return
            time.sleep(10)


def _get_updates(offset):
    r = requests.post(API.format(token=_config["token"], method="getUpdates"),
                      json={"offset": offset, "timeout": POLL_TIMEOUT, "allowed_updates": ["message"]},
                      timeout=POLL_TIMEOUT + 10)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", r.status_code))
    return data["result"]


# ──────────────────────────────────────────────────────────
# START
# ──────────────────────────────────────────────────────────
def start(handler):
    """handler(text) -> reply text. Starts listening for messages in the background."""
    global _config, _handler
    _config, _handler = _load(), handler
    if not enabled():
        if not CONFIG_FILE.exists():
            print("[Phone] Phone link off — see phone_link.py to set up Telegram.")
        else:
            print("[Phone] Phone link off — paste your bot token into telegram.json.")
        return
    print("[Phone] Phone link on" + ("." if paired() else " — message your bot to pair it."))
    Thread(target=_poll, daemon=True).start()
