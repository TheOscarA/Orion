"""News headlines and the daily text."""
import webbrowser

from orion import skill, say, speak, speak_while, play_sound, remember_exchange, \
    ui_show_transcript, ui_update_news
from helpers.Get_News import get_news


@skill(group="info", description="""
    Fetch and read the latest news headlines.
    e.g. "what is happening today", "show me the news"
    """, fast=[r"(?:what(?:'s| is) )?(?:the )?(?:latest )?news|(?:read|tell) me the news|what(?:'s| is) in the news"])
def cmd_news():
    ui_show_transcript("Fetching news...")
    try:
        items     = speak_while("Fetching the latest news, sir.", get_news)
        headlines = [str(item) for item in items]
        ui_update_news(headlines)
        ui_show_transcript("News headlines loaded.")
        speak("Here are the latest headlines, sir. " + ". ".join(headlines[:3]))
        remember_exchange("What is the latest news?", " | ".join(headlines[:6]))
    except Exception as e:
        play_sound("error")
        say(f"Could not retrieve news, sir: {e}")


@skill(group="info", description="Open the daily Bible text on JW.org.",
       fast=[r"(?:open |show me |read )?(?:the |my )?daily text"])
def cmd_daily_text():
    webbrowser.open("https://wol.jw.org/en/wol/h/r1/lp-e")
    ui_show_transcript("Opened daily text.")
    speak("Opened the daily text, sir.")
