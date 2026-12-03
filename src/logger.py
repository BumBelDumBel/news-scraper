"""Small console logger with colour-coded levels.

Deliberately not built on the stdlib ``logging`` module: the application only
needs five levels, a component prefix and coloured output, without handlers,
formatters or a logger hierarchy.

The ``debug`` level is off by default; ``-v``/``--verbose`` switches it on for the
whole application (``python main.py -v <command>``), so the per-article chatter
stays out of the way.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"

_LEVEL_COLOURS = {
    "DEBUG": "\033[90m",    # grey
    "INFO": "\033[36m",     # cyan
    "WARNING": "\033[33m",  # yellow
    "ERROR": "\033[31m",    # red
    "FATAL": "\033[91m",    # bright red
}
_LEVEL_WIDTH = max(len(level) for level in _LEVEL_COLOURS)


class Logger:
    """Writes timestamped, optionally coloured messages to a stream."""

    def __init__(self, stream=None, colour: bool | None = None, debug: bool = False) -> None:
        self._stream = stream if stream is not None else sys.stdout
        self._debug = debug
        if colour is None:
            # Honour the de-facto NO_COLOR convention and non-interactive output.
            interactive = getattr(self._stream, "isatty", lambda: False)()
            colour = "NO_COLOR" not in os.environ and interactive
        self._colour = colour

    def debug(self, message: str, component: str = "") -> None:
        """Per-item detail, silent unless debug is enabled."""
        if self._debug:
            self._write("DEBUG", message, component)

    def enable_debug(self) -> None:
        """Switch debug on for every component sharing this logger.

        The command line carries the choice, and the command line is only known
        once the arguments are parsed, which happens after the logger is built.
        """
        self._debug = True

    @property
    def debug_enabled(self) -> bool:
        return self._debug

    def info(self, message: str, component: str = "") -> None:
        self._write("INFO", message, component)

    def warning(self, message: str, component: str = "") -> None:
        self._write("WARNING", message, component)

    def error(self, message: str, component: str = "") -> None:
        self._write("ERROR", message, component)

    def fatal(self, message: str, component: str = "") -> None:
        self._write("FATAL", message, component)

    def plain(self, message: str) -> None:
        """Unformatted output, used for the help page."""
        self._emit(message)

    def _emit(self, line: str) -> None:
        """One write call per line, newline included.

        ``print`` would send the text and the newline as two writes, and feed
        threads log concurrently: two half-lines could interleave into one
        garbled line. A single write cannot be split.
        """
        self._stream.write(line + "\n")

    def _write(self, level: str, message: str, component: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        label = level.ljust(_LEVEL_WIDTH)
        prefix = f" [{component}]" if component else ""
        if self._colour:
            stamp = f"{_DIM}{stamp}{_RESET}"
            label = f"{_LEVEL_COLOURS[level]}{label}{_RESET}"
            prefix = f"{_DIM}{prefix}{_RESET}"
            if level == "FATAL":
                message = f"{_BOLD}{message}{_RESET}"
        self._emit(f"{stamp} {label}{prefix} {message}")
