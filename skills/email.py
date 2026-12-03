"""
Email (Gmail, read-only): "summarise my emails", "read me the one from Amazon".
Summaries are written by the local model — your email doesn't leave the laptop
except to/from Google itself. Setup: see gmail_control.py.
"""
from datetime import datetime

from orion import (skill, say, speak_while, play_sound, stream_response, chat_system_prompt,
                   reply_length, show_card, ui_set_status, AI_MODEL)
from orion import request as current_request
import helpers.gmail_control as gmail

_CATEGORIES = {"primary", "promotions", "social", "updates", "forums", "all"}


def _when(d) -> str:
    if not d:
        return ""
    now = datetime.now(d.tzinfo)
    if d.date() == now.date():
        return d.strftime("%H:%M")
    if (now.date() - d.date()).days == 1:
        return "yesterday"
    return d.strftime("%a %d %b")


def _line(m: dict) -> str:
    return f"{m['from']} — {m['subject']}"


@skill(group="email", description="""
    Check and summarise sir's unread emails.
    category = "primary" (default — his real inbox), or "promotions", "social",
    "updates", or "all" if he asks for those.
    e.g. "summarise my emails", "any new emails?", "anything important in my inbox",
         "check my promotions" -> {"category": "promotions"}
    """, fast=[
        r"(?:summari[sz]e|check|read|go through|catch me up on) (?:my )?(?:e-?mails?|inbox)"
        r"|(?:have i got|do i have|are there|got) any (?:new |unread )?e-?mails?"
        r"|any (?:new |unread )?e-?mails?|what(?:'s| is) in my inbox|(?:my )?e-?mails?",
    ])
def cmd_email_summary(category: str = "primary"):
    category = (category or "primary").lower().strip()
    category = category if category in _CATEGORIES else "primary"
    ui_set_status("understanding")
    try:
        mails = speak_while("Checking your inbox, sir.", gmail.unread, category)
    except gmail.EmailError as e:
        play_sound("error")
        say(f"I couldn't get to your email, sir. {e}")
        return
    except Exception as e:
        print(f"[Email] {type(e).__name__}: {e}")
        play_sound("error")
        say("I couldn't reach Gmail just now, sir.")
        return

    where = "" if category == "primary" else f" in {category}"
    if not mails:
        say(f"No unread emails{where} from the last few days, sir.")
        return
    show_card(f"Inbox · {len(mails)} unread", [_line(m) for m in mails[:8]])
    listing = "\n".join(f"- From {m['from']} ({_when(m['date'])}): \"{m['subject']}\" — {m['snippet'][:160]}"
                        for m in mails)
    asked = current_request.user_input or "summarise my emails"
    stream_response(
        prompt=(f"Sir asked: \"{asked}\". Here are his {len(mails)} unread emails{where} "
                f"(newest first):\n{listing}\n\n"
                f"Start by saying how many unread there are. Then tell him what actually needs "
                f"his attention or a reply, and lump the rest together briefly (newsletters, "
                f"receipts, notifications). Don't read every subject out. Never invent "
                f"anything that isn't in these emails."),
        system=chat_system_prompt(asked),
        model=AI_MODEL,
        show_ui=True,
        max_sentences=reply_length(spoken=4, typed=12),
        remember_as=f"{asked} (unread: " + "; ".join(_line(m) for m in mails[:10]) + ")",
    )


@skill(group="email", description="""
    Read or summarise one specific email. about = who it's from or what it's about.
    e.g. "read me the email from Amazon" -> {"about": "Amazon"},
         "what did the interviewer say" -> {"about": "interview"}
    """)
def cmd_read_email(about: str):
    about = (about or "").strip().strip('"')
    if not about:
        say("Which email, sir? Tell me who it's from or what it's about.")
        return
    ui_set_status("understanding")
    q = f'newer_than:30d (from:"{about}" OR subject:"{about}" OR "{about}") -in:spam -in:trash'
    try:
        found = speak_while("Looking for it, sir.", gmail.find, q, 5)
        if not found:
            say(f"I can't find a recent email about {about}, sir.")
            return
        mail = found[0]
        text = gmail.body(mail["id"])
    except gmail.EmailError as e:
        play_sound("error")
        say(f"I couldn't get to your email, sir. {e}")
        return
    except Exception as e:
        print(f"[Email] {type(e).__name__}: {e}")
        play_sound("error")
        say("I couldn't reach Gmail just now, sir.")
        return

    show_card("Email", [mail["from"], mail["subject"], _when(mail["date"])])
    asked = current_request.user_input or f"read the email about {about}"
    stream_response(
        prompt=(f"Sir asked: \"{asked}\". Here is the email.\nFrom: {mail['from']} <{mail['address']}>\n"
                f"Subject: {mail['subject']}\nReceived: {_when(mail['date'])}\n---\n{text}\n---\n"
                "Tell sir what it says: who it's from, the point of it, and anything he needs "
                "to do or reply to (with dates/times). Summarise rather than reading it out "
                "word for word, unless he asked for it word for word."),
        system=chat_system_prompt(asked),
        model=AI_MODEL,
        show_ui=True,
        max_sentences=reply_length(spoken=4, typed=14),
        remember_as=f"{asked} (email from {mail['from']}: {mail['subject']})",
    )
