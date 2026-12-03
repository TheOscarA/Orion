"""The to-do list (Google Tasks)."""
import re

from orion import skill, say, ask_model, remember_exchange, router_context, ui_update_todo
from helpers.todo_control import add_task, read_tasks, complete_task, remove_task, \
    clear_completed, get_tasks_for_ui

_TODO = r"(?:to-?do|to do)"

# "add that to my to-do list" — "that" is something Orion just said
_REFERS_BACK = re.compile(
    r"^(?:(?:just|please|then|now)\s+)*(?:add\s+|put\s+)?(?:that|it|this|those|what you (?:just )?said)\b"
    r"|\bto-?do list\b|\bto do list\b|^add\b", re.I)


def _resolve_task(task: str) -> str:
    """If the task is really 'that', work out what 'that' was."""
    if not _REFERS_BACK.search(task.strip()) or not router_context:
        return task
    said, replied = router_context[-1]
    answer = ask_model(
        f'Orion said: "{replied}"\nThe user replied: "{task}"\n'
        "The user wants to add something to their to-do list — usually something Orion "
        "just mentioned. If the user's own words already name the task, use those. "
        "Write that to-do item as a short task (under 12 words), nothing else. "
        "If it's unclear, write UNCLEAR.")
    answer = answer.strip().strip('"\'.').split("\n")[0]
    if not answer or "UNCLEAR" in answer.upper() or len(answer.split()) > 15:
        return task
    print(f"[Todo] '{task}' -> '{answer}'")
    return answer


@skill(group="todo", description="""
    Add a task to the persistent to-do list.
    e.g. "add buy milk to my to-do list", "remind me to call mum"
    """, needs_words=r"\badd|\bput\b|to-?do|to do|\blist\b|remind|note|write .* down|jot")
def cmd_todo_add(task: str):
    say(add_task(_resolve_task(task)))
    ui_update_todo(get_tasks_for_ui())


@skill(group="todo", description="""
    Read out all pending tasks.
    e.g. "what's on my to-do list", "what do I need to do"
    """, fast=[rf"what(?:'s| is) on my {_TODO} list|(?:read|show)(?: me)? my {_TODO} list|what do i need to do(?: today)?"])
def cmd_todo_read():
    msg = read_tasks()
    say(msg)
    remember_exchange("What is on my to-do list?", msg)


@skill(group="todo", description="""
    Mark a task as complete.
    e.g. "mark buy milk as done", "I finished calling mum"
    """)
def cmd_todo_complete(task: str):
    say(complete_task(task))
    ui_update_todo(get_tasks_for_ui())


@skill(group="todo", description="""
    Remove a task from the list.
    e.g. "remove buy milk from my list"
    """, needs_words=r"remove|delete|take .* off|cross .* off|get rid|scrap")
def cmd_todo_remove(task: str):
    say(remove_task(task))
    ui_update_todo(get_tasks_for_ui())


@skill(group="todo", description="""
    Clear all completed tasks.
    e.g. "clear my completed tasks"
    """, needs_words=r"clear|remove|delete|tidy")
def cmd_todo_clear_done():
    say(clear_completed())
    ui_update_todo(get_tasks_for_ui())
