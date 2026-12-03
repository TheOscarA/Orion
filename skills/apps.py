"""Opening and closing apps."""
from orion import skill, say, speak, ui_show_transcript
from helpers.application_control import open_application, close_application


@skill(group="apps", description="""
    Open an application.
    e.g. "open Spotify", "launch Chrome"
    """)
def cmd_open_app(app_name: str):
    opened = open_application(app_name)
    if opened:
        say(f"Opening {opened}, sir.")
    else:
        say(f"I can't find an app called {app_name}, sir.")


@skill(group="apps", description="""
    Close an application.
    e.g. "close Spotify", "kill Chrome"
    """, needs_words=r"close|quit|kill|exit|shut")
def cmd_close_app(app_name: str):
    ui_show_transcript(f"Closing {app_name}")
    close_application(app_name)
    speak(f"Closing {app_name}, sir.")
