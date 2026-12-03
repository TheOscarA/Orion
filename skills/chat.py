"""Conversation — anything that isn't a command. Always last in the router's list."""
import re

from orion import skill, stream_response, chat_system_prompt, request, AI_MODEL, \
    ROUTING_FAILED_NOTE, WISH_NOTE, ui_set_status, ui_show_transcript

# How many sentences Orion may speak in a chat reply (enforced in code)
CHAT_SENTENCES    = 2
EXPLAIN_SENTENCES = 4
# Typed in chat mode — nobody has to listen, so he can say a bit more
# (list items count as sentences, so these are generous — the note keeps him concise)
TYPED_SENTENCES   = 15
TYPED_EXPLAIN     = 40

TYPED_NOTE = (" Note: sir typed this in chat mode, so your reply is read, not heard — "
              "ignore the rule about markdown. Use simple markdown when it helps: **bold**, "
              "short bullet or numbered lists (each item on its own line), `code` and code "
              "blocks. Still answer first and stay concise; go longer only when the "
              "question needs it.")
_EXPLAIN_WORDS = re.compile(
    r"\b(explain|tell me about|tell me more|describe|how does|how do|why does|why do|"
    r"what happened|walk me through|teach me|in detail|story)\b", re.I)


def chat_sentence_limit(message: str) -> int:
    explain = bool(_EXPLAIN_WORDS.search(message))
    if request.quiet:
        return TYPED_EXPLAIN if explain else TYPED_SENTENCES
    return EXPLAIN_SENTENCES if explain else CHAT_SENTENCES


@skill(group="chat", description="""
    Use for general questions, conversation, jokes, or anything that does not
    match any function above.
    message must be the user's exact words, copied verbatim.
    NEVER answer the question yourself — another step does that.
    e.g. "tell me a joke", "what is the speed of light"
    """)
def cmd_chat(message: str):
    """Streams the reply sentence by sentence so Orion starts speaking immediately."""
    ui_set_status("understanding")
    ui_show_transcript("Thinking...")
    if request.wish:
        note = WISH_NOTE                       # wanted a skill that doesn't exist yet
    else:
        note = ROUTING_FAILED_NOTE if request.routing_failed else request.chat_note
    if request.quiet:
        note += TYPED_NOTE
    stream_response(
        prompt  = message,
        system  = chat_system_prompt(message) + note,
        model   = AI_MODEL,
        show_ui = True,
        max_sentences = chat_sentence_limit(message),
    )
