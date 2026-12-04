"""Lock the Windows screen (same as Win+L)."""
from orion import skill, say, play_sound


@skill(
    group="system",
    description="""
    Lock the computer's screen (the Windows lock screen, like Win+L). Does NOT shut
    down, restart, sleep or log off; use the shutdown/restart skills for those.
    """,
    examples=["lock the screen", "lock my laptop", "lock the computer", "lock it up, I'm heading out"],
    fast=[r"lock (?:the |my )?(?:screen|computer|laptop|pc|machine|workstation)(?: now)?"],
    needs_words=r"\block",
)
def cmd_lock_screen():
    try:
        import ctypes
        try:
            play_sound("sleep", wait=True)
        except Exception as e:
            print(f"[lock_screen] sound: {e}")
        say("Locking the screen, sir.")
        ok = ctypes.windll.user32.LockWorkStation()
        if not ok:
            say("I couldn't lock the screen, sir.")
    except Exception as e:
        print(f"[lock_screen] {e}")
        say("I couldn't lock the screen, sir.")
