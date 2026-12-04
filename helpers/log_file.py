"""
ORION MK2 — helpers/log_file.py
────────────────────────────────────────────────────────────
Everything Orion prints also goes to a log file, so nothing's lost when a
window closes (e.g. after "restart yourself"). Crash reports go there too.

  logs/orion-2026-12-04_19-20-05.log    one file per run, with the time on each line

Only the last KEEP runs are kept. The logs folder is private (in .gitignore).
Standard library only, and imported before anything else in main.py.
────────────────────────────────────────────────────────────
"""
import sys
import time
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
KEEP = 15                       # runs to keep

log_path: Path | None = None
_file = None


class _Tee:
    """Writes to the console as normal and to the log file, timestamped."""
    def __init__(self, stream, file):
        self._stream, self._file, self._line_start = stream, file, True

    def write(self, text):
        try:
            self._stream.write(text)
        except Exception:
            pass                                      # e.g. no console (pythonw)
        try:
            out = []
            for part in text.splitlines(keepends=True):
                if self._line_start:
                    out.append(time.strftime("%H:%M:%S "))
                out.append(part)
                self._line_start = part.endswith("\n")
            self._file.write("".join(out))
            self._file.flush()
        except Exception:
            pass
        return len(text)

    def flush(self):
        for s in (self._stream, self._file):
            try:
                s.flush()
            except Exception:
                pass

    def __getattr__(self, name):                       # fileno, isatty, encoding…
        return getattr(self._stream, name)


_CRASH = ("Fatal Python error", "access violation", "stack overflow", "Windows fatal exception: code 0xc")


def _last_run_crashed() -> Path | None:
    """The previous run's log, if it ended in a real crash."""
    logs = sorted(LOG_DIR.glob("orion-*.log"))
    if not logs:
        return None
    try:
        tail = logs[-1].read_text(encoding="utf-8", errors="replace")[-6000:]
    except Exception:
        return None
    return logs[-1] if any(c in tail for c in _CRASH) else None


def start():
    """Start logging this run. Returns the open log file (for crash reports)."""
    global log_path, _file
    LOG_DIR.mkdir(exist_ok=True)
    crashed = _last_run_crashed()
    log_path = LOG_DIR / time.strftime("orion-%Y-%m-%d_%H-%M-%S.log")
    _file = open(log_path, "a", encoding="utf-8", buffering=1)
    sys.stdout = _Tee(sys.stdout, _file)
    sys.stderr = _Tee(sys.stderr, _file)
    for old in sorted(LOG_DIR.glob("orion-*.log"))[:-KEEP]:
        try:
            old.unlink()
        except Exception:
            pass
    print(f"[Log] Writing to logs/{log_path.name}")
    if crashed:
        print(f"[Log] The last run ended with an error. See logs/{crashed.name}")
    return _file
