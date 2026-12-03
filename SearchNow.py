"""
SearchNow.py — opening searches in the browser for ORION MK2
──────────────────────────────────────────────────────────────
YouTube, Google and Wikipedia searches in a browser tab.

Answering a question from the web (no tab) is skills/web_answer.py;
reading a web page is skills/webpage.py.
"""

import webbrowser


def searchYoutube(query: str, _ui=None):
    """
    Open a YouTube search in the browser.
    For voice-triggered playback Orion uses keyboard shortcuts
    on Spotify — YouTube is browser-only.
    """
    query = query.strip()
    if not query:
        return
    url = "https://www.youtube.com/results?search_query=" + query.replace(" ", "+")
    webbrowser.open(url)


def searchGoogle(query: str, _ui=None):
    """
    Open a Google search in the browser.
    For spoken answers use cmd_web_search instead — this is
    kept only for cases where the user explicitly wants a
    browser tab opened.
    """
    query = query.strip()
    if not query:
        return
    url = "https://www.google.com/search?q=" + query.replace(" ", "+")
    webbrowser.open(url)


def searchWikipedia(query: str, _ui=None):
    """
    Open a Wikipedia search in the browser.
    For spoken summaries cmd_web_search handles this better.
    """
    query = query.strip()
    if not query:
        return
    url = "https://en.wikipedia.org/w/index.php?search=" + query.replace(" ", "+")
    webbrowser.open(url)
