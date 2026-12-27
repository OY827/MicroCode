from __future__ import annotations

import codecs
import os
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from microcode.agent.cancel import TurnCancelled

OutputCallback = Callable[[str], None]


@dataclass
class ProcessOutcome:
    """Final stdout/stderr after one foreground process exits, times out, or is cancelled."""

    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False


@dataclass
class _Capture:
    stdout: list[str] = field(default_factory=list)
    stderr: list[str] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)
    pending: list[str] = field(default_factory=list)

    def add(self, stream: str, chunk: str) -> None:
        if not chunk:
            return
        with self.lock:
            if stream == "stderr":
                self.stderr.append(chunk)
            else:
                self.stdout.append(chunk)
            self.pending.append(chunk)

    def drain(self) -> str:
        with self.lock:
            text = "".join(self.pending)
            self.pending.clear()
            return text

    def text(self) -> tuple[str, str]:
        with self.lock:
            return "".join(self.stdout), "".join(self.stderr)


def stop_process(proc: subprocess.Popen) -> None:
    """End one process and its children. Windows uses the existing taskkill path."""

    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            check=False,
        )
    else:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def emit_tool_output(context: object, text: str) -> None:
    """Send one incremental chunk when the current turn asked for tool output."""

    callback = getattr(context, "on_tool_output", None)
    if callback is not None and text:
        callback(text)


def run_streaming(
    argv: list[str] | None = None,
    *,
    command: str | None = None,
    cwd: str,
    timeout: float,
    cancel: object | None = None,
    on_output: OutputCallback | None = None,
) -> ProcessOutcome:
    """Run argv without a shell, or a shell command string, until exit, timeout, or cancel."""

    if command is not None:
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
    elif argv is not None:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
    else:
        raise ValueError("argv or command is required")
    capture = _Capture()
    readers = [
        threading.Thread(target=_read_pipe, args=(proc.stdout, "stdout", capture), daemon=True),
        threading.Thread(target=_read_pipe, args=(proc.stderr, "stderr", capture), daemon=True),
    ]
    for reader in readers:
        reader.start()

    deadline = time.monotonic() + float(timeout)
    timed_out = False
    cancelled = False
    try:
        while True:
            _flush(capture, on_output)
            if cancel is not None and getattr(cancel, "is_cancelled", lambda: False)():
                cancelled = True
                stop_process(proc)
                break
            if proc.poll() is not None:
                break
            if time.monotonic() >= deadline:
                timed_out = True
                stop_process(proc)
                break
            time.sleep(0.02)
    finally:
        for reader in readers:
            reader.join(timeout=2)
        if proc.stdout is not None:
            proc.stdout.close()
        if proc.stderr is not None:
            proc.stderr.close()
        _flush(capture, on_output)

    stdout, stderr = capture.text()
    if cancelled:
        raise TurnCancelled()
    return ProcessOutcome(
        returncode=None if timed_out else proc.returncode,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        cancelled=cancelled,
    )


def _read_pipe(pipe, stream: str, capture: _Capture) -> None:
    if pipe is None:
        return
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        while True:
            raw = pipe.read1(1024) if hasattr(pipe, "read1") else pipe.read(1024)
            if not raw:
                tail = decoder.decode(b"", final=True)
                if tail:
                    capture.add(stream, tail)
                break
            capture.add(stream, decoder.decode(raw))
    except (OSError, ValueError):
        return


def _flush(capture: _Capture, on_output: OutputCallback | None) -> None:
    chunk = capture.drain()
    if chunk and on_output is not None:
        on_output(chunk)
