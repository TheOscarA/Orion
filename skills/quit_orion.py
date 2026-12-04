"""Close Orion himself for good and unload the Ollama model from VRAM."""
import os
import time

from orion import skill, say, show_card, AI_MODEL

_OLLAMA = "http://localhost:11434"


def _unload_models():
    """Ask Ollama to drop every loaded model from memory. Returns (unloaded, failed)."""
    import requests

    names = []
    try:
        r = requests.get(f"{_OLLAMA}/api/ps", timeout=5)
        r.raise_for_status()
        names = [m.get("name") or m.get("model") for m in r.json().get("models", [])]
        names = [n for n in names if n]
    except Exception as e:
        print(f"[Quit Orion] Couldn't list loaded models: {e}")
        names = [AI_MODEL]

    unloaded, failed = [], []
    for name in names:
        try:
            r = requests.post(
                f"{_OLLAMA}/api/generate",
                json={"model": name, "prompt": "", "keep_alive": 0, "stream": False},
                timeout=15,
            )
            r.raise_for_status()
            unloaded.append(name)
        except Exception as e:
            print(f"[Quit Orion] Couldn't unload {name}: {e}")
            failed.append(name)
    return unloaded, failed


@skill(
    group="orion",
    description="""
    Shut ORION himself down completely: unload the AI model from the graphics
    card's memory (VRAM) and close the assistant program without starting it
    again. This does NOT shut down the computer; use the system shutdown skill
    for that. To close and start Orion again, use restart Orion instead.
    """,
    examples=[
        "terminate yourself and clear the model out of VRAM",
        "shut yourself down, Orion",
        "turn yourself off and unload the model",
        "quit Orion",
    ],
    fast=[r"(?:shut|turn|switch) yourself (?:off|down)|terminate yourself|(?:quit|close|exit) orion"],
    needs_words=r"terminate|shut|turn (?:yourself )?off|switch (?:yourself )?off|quit|close|exit|unload",
)
def cmd_quit_orion():
    try:
        unloaded, failed = _unload_models()
    except Exception as e:
        print(f"[Quit Orion] Unload failed: {e}")
        unloaded, failed = [], [AI_MODEL]

    lines = ["Orion is shutting down."]
    if unloaded:
        lines.append("Unloaded: " + ", ".join(unloaded))
    if failed:
        lines.append("Couldn't unload: " + ", ".join(failed))
    if not unloaded and not failed:
        lines.append("No model was loaded.")

    try:
        show_card("Shutting down", lines, seconds=5)
        if failed:
            say("I couldn't clear the model from memory, sir, but I'm shutting down anyway. Goodbye.")
        else:
            say("Model unloaded. Shutting down, sir. Goodbye.")
        time.sleep(1.5)  # let typed/phone replies go out before closing
    except Exception as e:
        print(f"[Quit Orion] {e}")
    os._exit(0)
