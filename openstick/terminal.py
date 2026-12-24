"""
Central terminal output hub for OpenStick Installer.

All modules print through `out()` instead of the builtin `print()`. When no
TUI sink is registered, `out()` delegates directly to `print()` with identical
semantics (including `sep`, `end`, `file`, `flush` kwargs), so legacy/headless
behaviour and existing tests are preserved.

When the Textual app is running, it registers a sink; every line is routed to
the TUI log panel instead of the raw terminal.
"""

import sys
import threading
from typing import Callable, Optional, List

_lock = threading.RLock()

# Optional per-operation progress hook: report_progress(fraction: Optional[float], status: str)
_progress_cb: Optional[Callable[[Optional[float], str], None]] = None

# Optional live status hook for spinners: status_cb(text: str)
_status_cb: Optional[Callable[[str], None]] = None

# Log sink: receives complete lines. Callable[str] -> None
_sink: Optional[Callable[[str], None]] = None

# Buffer for `end=""` fragment writes (e.g. the EDL wait dots).
_pending: List[str] = []


def set_sink(sink: Optional[Callable[[str], None]]) -> None:
    """Register (or clear with None) the TUI log sink."""
    global _sink, _pending
    with _lock:
        _sink = sink
        _pending = []


def set_progress_callback(cb: Optional[Callable[[Optional[float], str], None]]) -> None:
    """Register a progress callback: cb(fraction_or_None, status_text)."""
    global _progress_cb
    _progress_cb = cb


def set_status_callback(cb: Optional[Callable[[str], None]]) -> None:
    """Register a live status callback used by long-running spinners."""
    global _status_cb
    _status_cb = cb


def report_progress(fraction: Optional[float], status: str = "") -> None:
    """Report flashing/backup progress to the TUI (no-op in legacy mode)."""
    cb = _progress_cb
    if cb is not None:
        try:
            cb(fraction, status)
        except Exception:
            pass


def spinner_status(text: str) -> None:
    """
    Live spinner/status update. In legacy mode this rewrites the current
    terminal line; in TUI mode it updates the status bar.
    """
    cb = _status_cb
    if cb is not None:
        try:
            cb(text)
        except Exception:
            pass
    else:
        sys.stdout.write(text)
        sys.stdout.flush()


def spinner_clear() -> None:
    """Erase the legacy inline spinner line (no-op when a TUI owns output)."""
    if _status_cb is None:
        sys.stdout.write("\r" + " " * 70 + "\r")
        sys.stdout.flush()


def _emit_to_sink(line: str) -> None:
    sink = _sink
    if sink is not None:
        try:
            sink(line)
        except Exception:
            pass


def out(*args, **kwargs) -> None:
    """
    Drop-in replacement for builtin print().

    Routes text to the registered TUI sink when present; otherwise delegates
    to builtin print(). Fragment writes (end="") are buffered until a
    newline-terminated write completes them.
    """
    sep = kwargs.get("sep", " ")
    end = kwargs.get("end", "\n")
    text = sep.join(str(a) for a in args)

    with _lock:
        if _sink is not None:
            _pending.append(text)
            if end == "\n":
                line = "".join(_pending).rstrip("\n")
                _pending.clear()
                _emit_to_sink(line)
            return
        # Legacy path: exact print() semantics (dynamic sys.stdout lookup
        # keeps test patches like patch("sys.stdout", ...) working).
        kwargs["file"] = kwargs.get("file", sys.stdout)
        if kwargs["file"] is None:
            kwargs["file"] = sys.stdout
        print(text, end=end, **{k: v for k, v in kwargs.items() if k != "end"})
