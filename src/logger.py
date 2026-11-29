"""Small console logger with colour-coded levels.

Deliberately not built on the stdlib ``logging`` module: the application only
needs four levels, a component prefix and coloured output, without handlers,
formatters or a logger hierarchy.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"

_LEVEL_COLOURS = {
    "INFO": "\033[36m",     # cyan
    "WARNING": "\033[33m",  # yellow
    "ERROR": "\033[31m",    # red
    "FATAL": "\033[91m",    # bright red
}
_LEVEL_WIDTH = max(len(level) for level in _LEVEL_COLOURS)


class Logger:
    """Writes timestamped, optionally coloured messages to a stream."""

    def __init__(self, stream=None, colour: bool | None = None) -> None:
        self._stream = stream if stream is not None else sys.stdout
        if colour is None:
            # Honour the de-facto NO_COLOR convention and non-interactive output.
            interactive = getattr(self._stream, "isatty", lambda: False)()
            colour = "NO_COLOR" not in os.environ and interactive
        self._colour = colour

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
        print(message, file=self._stream)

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
        print(f"{stamp} {label}{prefix} {message}", file=self._stream)
