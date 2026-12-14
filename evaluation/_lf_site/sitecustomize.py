"""Force LF text writes for the official SWE-bench subprocess on Windows.

``Path.write_text`` otherwise emits CRLF. The harness copies ``eval.sh`` into a
Linux container, and bash then treats the carriage return as part of each command.
This module is loaded only when that subprocess puts this directory on ``PYTHONPATH``.
"""

import builtins
import io

_open = builtins.open


def _lf_open(
    file,
    mode="r",
    buffering=-1,
    encoding=None,
    errors=None,
    newline=None,
    closefd=True,
    opener=None,
):
    writing = isinstance(mode, str) and "b" not in mode and any(flag in mode for flag in "wax+")
    if newline is None and writing:
        newline = "\n"
    return _open(file, mode, buffering, encoding, errors, newline, closefd, opener)


builtins.open = _lf_open
io.open = _lf_open
