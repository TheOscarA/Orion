"""
Reading a web page: "summarise this https://…", or a question about it.
Fetches the page, pulls out the readable text and has the model answer.
Works best typed (paste the link in chat mode).
"""
import re
from html import unescape
from html.parser import HTMLParser

import requests

from orion import (skill, say, speak_while, play_sound, stream_response, chat_system_prompt,
                   reply_length, AI_MODEL)
from orion import request as current_request

MAX_CHARS = 8000          # how much of the page the model reads (its memory is limited)
_URL = r"(?P<url>(?:https?://|www\.)\S+)"


class _TextOnly(HTMLParser):
    """Keeps a page's readable text; skips scripts, menus, footers and so on."""
    SKIP = {"script", "style", "noscript", "nav", "footer", "header", "aside", "form",
            "svg", "button", "iframe"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"}

    def __init__(self):
        super().__init__()
        self.parts, self.skipping, self.title, self._in_title = [], 0, "", False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skipping += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skipping:
            self.skipping -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skipping:
            self.parts.append(data)

    def text(self) -> str:
        t = unescape("".join(self.parts))
        t = re.sub(r"[ \t\r\f\v]+", " ", t)
        lines = [l.strip() for l in t.split("\n")]
        return "\n".join(l for l in lines if len(l) > 2)


def _fetch(url: str) -> tuple[str, str]:
    """(title, text) of a page."""
    r = requests.get(url, timeout=12, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Orion/2 (personal assistant)"})
    r.raise_for_status()
    if "html" not in r.headers.get("content-type", "html"):
        raise ValueError(f"that link isn't a web page ({r.headers.get('content-type')})")
    p = _TextOnly()
    p.feed(r.text)
    return p.title.strip(), p.text()


def _original_url(url: str) -> str:
    """The fast path lowercases text — get the link back exactly as typed."""
    m = re.search(re.escape(url), current_request.user_input or "", re.I)
    url = m.group(0) if m else url
    url = url.rstrip(".,!?)\"'")
    return url if url.startswith("http") else "https://" + url


@skill(group="web", description="""
    Read a web page and summarise it or answer a question about it. ONLY when the user
    gives a link (http… or www…). url = the link exactly; request = what they asked.
    e.g. "summarise https://example.com/article", "what does this page say about prices www.shop.com"
    """, fast=[
        (rf".*?{_URL}.*", lambda m: {"url": m.group("url"), "request": ""}),
    ])
def cmd_read_webpage(url: str, request: str = ""):
    url  = _original_url(url)
    asks = request or current_request.user_input or "Summarise this page."
    try:
        title, text = speak_while("Reading the page, sir.", _fetch, url)
    except Exception as e:
        print(f"[Webpage] {url}: {type(e).__name__}: {e}")
        play_sound("error")
        say("I couldn't open that page, sir. It may block assistants like me, or need a login.")
        return
    if len(text) < 200:
        say("That page doesn't have much readable text, sir. It probably builds itself "
            "with JavaScript, which I can't run.")
        return
    cut = len(text) > MAX_CHARS
    print(f"[Webpage] {title or url}: {len(text)} chars{' (trimmed)' if cut else ''}")
    stream_response(
        prompt=(f"Sir shared this web page: {url}\nTitle: {title}\n"
                f"Page text{' (the first part only)' if cut else ''}:\n---\n{text[:MAX_CHARS]}\n---\n\n"
                f"Sir said: \"{asks}\"\n"
                "Answer from the page. If he just wants a summary, give the main points."),
        system=chat_system_prompt(asks),
        model=AI_MODEL,
        show_ui=True,
        max_sentences=reply_length(spoken=4, typed=10),
        remember_as=f"{asks} (about the page {title or url})",
    )
