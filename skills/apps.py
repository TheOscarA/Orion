"""Opening and closing apps."""
from orion import skill, speak, ui_show_transcript
from application_control import open_application, close_application


@skill(group="apps", description="""
    Open an application.
    e.g. "open Spotify", "launch Chrome"
    """)
def cmd_open_app(app_name: str):
    ui_show_transcript(f"Opening {app_name}")
    open_application(app_name)
    speak(f"Opening {app_name}, sir.")


@skill(group="apps", description="""
    Close an application.
    e.g. "close Spotify", "kill Chrome"
    """, needs_words=r"close|quit|kill|exit|shut")
def cmd_close_app(app_name: str):
    ui_show_transcript(f"Closing {app_name}")
    close_application(app_name)
    speak(f"Closing {app_name}, sir.")
