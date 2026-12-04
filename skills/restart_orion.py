"""Restart Orion himself (not the computer)."""
import os
import sys
import time
import subprocess

from orion import skill, say, show_card

# Runs in a separate, hidden Python process: waits for the old Orion to
# close, then starts main.py again in its own console window.
_WATCHER = (
    "import sys, time, subprocess\n"
    "pid = int(sys.argv[1]); cwd = sys.argv[2]; cmd = sys.argv[3:]\n"
    "try:\n"
    "    import psutil\n"
    "    psutil.Process(pid).wait(timeout=30)\n"
    "except Exception:\n"
    "    time.sleep(3)\n"
    "time.sleep(1.5)\n"
    "flags = subprocess.CREATE_NEW_CONSOLE if not cmd[0].lower().endswith('pythonw.exe') else 0\n"
    "subprocess.Popen(cmd, cwd=cwd, creationflags=flags)\n"
)


@skill(
    group="orion",
    description="""
    Restart ORION himself: close the assistant program and start it again
    (e.g. after changing a helper file). This does NOT restart the computer;
    for restarting the laptop or PC use the system restart skill. For just
    picking up new skill files, use reload skills instead.
    """,
    examples=[
        "restart yourself",
        "reboot yourself, Orion",
        "give yourself a restart",
        "relaunch Orion",
    ],
    fast=[r"(?:restart|reboot|relaunch) (?:yourself|orion)|give yourself a (?:restart|reboot)"],
    needs_words=r"restart|reboot|relaunch|start (?:yourself )?(?:up )?again",
)
def cmd_restart_orion():
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        main_py = os.path.join(root, "main.py")
        if not os.path.exists(main_py):
            say("I couldn't find my main file, sir, so I'd better not restart.")
            return

        python = sys.executable
        cmd = [python, main_py, *sys.argv[1:]]
        flags = (subprocess.DETACHED_PROCESS
                 | subprocess.CREATE_NEW_PROCESS_GROUP
                 | subprocess.CREATE_NO_WINDOW)
        subprocess.Popen(
            [python, "-c", _WATCHER, str(os.getpid()), root, *cmd],
            cwd=root,
            creationflags=flags,
            close_fds=True,
        )
    except Exception as e:
        print(f"[Restart Orion] Couldn't start the watcher: {e}")
        say("Sorry sir, I couldn't arrange a restart.")
        return

    show_card("Restarting", ["Orion is restarting.", "Back in a few seconds."], seconds=5)
    say("Restarting myself, sir. Back in a moment.")
    time.sleep(1.5)  # let typed/phone replies go out before closing
    os._exit(0)
