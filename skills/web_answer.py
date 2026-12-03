"""
Answering questions from the web: searches DuckDuckGo (no API key) and has
the model answer from the results. Streams into chat when typed; a short
spoken answer otherwise.
"""
from orion import (skill, say, speak_while, play_sound, stream_response, chat_system_prompt,
                   reply_length, ui_set_status, AI_MODEL)
from orion import request as current_request

MAX_RESULTS = 6


def _search(query: str) -> list[dict]:
    from ddgs import DDGS                 # pip install ddgs
    return list(DDGS().text(query, region="uk-en", max_results=MAX_RESULTS))


def _results_text(results: list[dict]) -> str:
    return "\n\n".join(f"[{i}] {r.get('title', '')} ({r.get('href', '')})\n{r.get('body', '')}"
                       for i, r in enumerate(results, 1))


@skill(group="web", description="""
    Look something up online and answer it. For anything that needs CURRENT or live
    information: news, results, records, prices, who currently holds a job or title,
    release dates, opening times, things after 2024.
    query = a good search engine query for it.
    NOT for things that don't change (definitions, science, history, maths) — that's cmd_chat.
    e.g. "who is the fastest man alive" -> {"query": "fastest man alive 100m world record"},
         "who won the Villa game", "how much is a PS5 right now",
         "look up when the next Marvel film comes out"
    """, fast=[
        (r"(?:look up|search (?:the web|online|the internet) for|search for) (?P<query>.+)",
         lambda m: {"query": m.group("query")}),
    ])
def cmd_web_search(query: str):
    ui_set_status("understanding")
    try:
        results = speak_while("Let me look that up, sir.", _search, query)
    except ImportError:
        say("I need the ddgs package for that, sir: pip install ddgs.")
        return
    except Exception as e:
        print(f"[Web] Search failed: {type(e).__name__}: {e}")
        play_sound("error")
        say("I couldn't reach the search engine just now, sir.")
        return
    if not results:
        say("I couldn't find anything on that, sir.")
        return
    print(f"[Web] {len(results)} results for {query!r}")
    asked = current_request.user_input or query          # his own words, not the search query
    stream_response(
        prompt=(f"Sir asked: \"{asked}\"\n\nWeb search results:\n{_results_text(results)}\n\n"
                "Answer sir's question using these results. Lead with the answer itself. "
                "If the results disagree or don't really answer it, say so honestly. "
                "Mention where it's from only if it matters (e.g. 'according to the BBC')."),
        system=chat_system_prompt(asked),
        model=AI_MODEL,
        show_ui=True,
        max_sentences=reply_length(spoken=3, typed=8),
        remember_as=asked,                # keep the search results out of the chat history
    )
