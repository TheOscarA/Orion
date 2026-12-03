"""Opening searches in the browser: Google, YouTube, Wikipedia.
(Answers from the web are in web_answer.py; reading a page is webpage.py.)"""
from orion import skill, ui_show_transcript
from helpers.SearchNow import searchGoogle, searchYoutube, searchWikipedia


@skill(group="web", description="""
    Open a Google search in the browser. ONLY when sir asks to search Google /
    open a search — to answer a question, use cmd_web_search instead.
    e.g. "google best Python tutorials", "search Google for cheap flights"
    """)
def cmd_search_google(query: str):
    ui_show_transcript(f"Searching Google for: {query}")
    searchGoogle(query, None)


@skill(group="web", description="""
    Search YouTube and open results in a browser.
    Use for specific music genre or artist requests e.g. "play some jazz",
    "put on lo-fi music", "play The Beatles", "find a coding playlist".
    Also for general YouTube searches e.g. "find a cooking tutorial on YouTube".
    """)
def cmd_search_youtube(query: str):
    ui_show_transcript(f"Searching YouTube for: {query}")
    searchYoutube(query, None)


@skill(group="web", description="""
    Open a Wikipedia search in the browser. ONLY when sir asks for Wikipedia by name.
    e.g. "open Wikipedia on the Roman Empire"
    """)
def cmd_search_wikipedia(query: str):
    ui_show_transcript(f"Searching Wikipedia for: {query}")
    searchWikipedia(query, None)
