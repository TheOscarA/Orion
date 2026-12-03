"""Orion himself: sleep, wake, widgets and reloading skills."""
from orion import skill, say, speak, hide_widget, clear_widgets, play_sound, awake, ui_set_status, ui_set_mode
from helpers.GreetMe import greetMe
import skill_system


@skill(group="orion", description="""
    Put ORION into sleep/standby mode.
    e.g. "go to sleep", "goodnight", "standby mode"
    """, needs_words=r"sleep|night|bed|standby|break|done|that's all|dismiss|rest")
def cmd_sleep():
    say("Alright sir, I will be available whenever you need me.")
    play_sound("sleep")
    ui_set_status("sleeping")
    # The conversation is kept — he remembers what you were talking about
    # when he wakes up (it's capped, so the oldest bits drop off on their own).
    awake.clear()


@skill(group="orion", description="Wake ORION from sleep.")
def cmd_wake_up():
    awake.set()
    ui_set_status("idle")
    greetMe(speak)


@skill(group="orion", description="""
    widget must be one of: timer, weather, forecast, calendar, nowplay, sysdiag, coin, memory, card
    e.g. "close the weather widget", "dismiss the timer", "hide diagnostics"
    """)
def cmd_close_widget(widget: str):
    """Dismiss a widget by voice."""
    hide_widget(widget)
    say(f"Closing the {widget} widget, sir.")


@skill(group="orion", description="""
    Close ALL the widgets on screen at once.
    e.g. "clear the screen", "close everything", "close all the widgets"
    """, needs_words=r"clear|close|tidy|hide|get rid|dismiss", fast=[
        r"(?:clear|tidy)(?: up)? (?:the |my )?(?:screen|widgets|desktop)"
        r"|(?:close|hide|dismiss|get rid of) (?:all|everything|all (?:the |of the |my )?widgets|the widgets)",
    ])
def cmd_clear_widgets():
    clear_widgets()
    say("All clear, sir.")


@skill(group="orion", description="""
    Switch the screen between typed chat and the normal workspace.
    mode = "chat" or "workspace".
    e.g. "switch to chat mode" -> {"mode": "chat"}, "back to the workspace" -> {"mode": "workspace"}
    """, fast=[
        (r"(?:switch to |go to |open |enter |start )?(?:the )?chat (?:mode|view)|(?:switch|go) to (?:the )?chat|open (?:the )?chat",
         lambda m: {"mode": "chat"}),
        (r"(?:switch to |go to |go back to |back to |open |exit chat(?: mode)?(?: and go)?(?: back)? to )?(?:the )?workspace(?: mode| view)?"
         r"|(?:exit|leave|close) (?:the )?chat(?: mode| view)?",
         lambda m: {"mode": "workspace"}),
    ])
def cmd_switch_mode(mode: str = "chat"):
    mode = "chat" if "chat" in str(mode).lower() else "workspace"
    ui_set_mode(mode)
    say("Chat mode, sir. Type away." if mode == "chat" else "Back to the workspace, sir.")


@skill(group="orion", description="""
    Reload Orion's skills from the skills folder (after adding or editing one).
    e.g. "reload skills", "reload your skills"
    """, fast=[r"reload (?:your |the |all |my )?(?:skills|abilities|plugins)"])
def cmd_reload_skills():
    count, failed = skill_system.load_skills()
    if failed:
        play_sound("error")
        names = ", ".join(f.replace("_", " ") for f in failed)
        say(f"Reloaded {count} skills, sir, but {names} didn't load. The details are in the terminal.")
    else:
        say(f"Reloaded {count} skills, sir.")
