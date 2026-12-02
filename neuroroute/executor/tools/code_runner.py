"""Run untrusted Python in a separate, restricted process.

Best-effort isolation, not a security boundary: `python -I` in a temporary
directory, an environment with only PATH, CPU and memory limits, and a prelude
that disables outgoing sockets. Generated code is only executed together with
tests; see `confidence.hard_checks`.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

DEFAULT_TIMEOUT_S = 10.0
DEFAULT_MEMORY_MB = 1024

# Prepended to every script: any attempt to open a network connection raises.
NETWORK_GUARD = """\
import socket as _socket

def _blocked(*args, **kwargs):
    raise OSError("network access is disabled in the sandbox")

class _BlockedSocket(_socket.socket):
    def connect(self, *args, **kwargs):
        _blocked()

    def connect_ex(self, *args, **kwargs):
        _blocked()

_socket.socket = _BlockedSocket
_socket.create_connection = _blocked
_socket.getaddrinfo = _blocked
del _socket
"""


@dataclass
class RunResult:
    ok: bool
    stdout: str = ""
    error: str = ""
    timed_out: bool = False

    @property
    def detail(self) -> str:
        if self.timed_out:
            return "timeout"
        return "ok" if self.ok else (self.error or "failed")


def _limits(cpu_s: int, memory_mb: int):  # pragma: no cover - runs in the child process
    def apply() -> None:
        import resource

        for limit, value in (
            (resource.RLIMIT_CPU, cpu_s),
            (resource.RLIMIT_AS, memory_mb * 1024 * 1024),
        ):
            # Not every platform allows every limit (e.g. RLIMIT_AS on macOS).
            with contextlib.suppress(ValueError, OSError):
                resource.setrlimit(limit, (value, value))

    return apply


async def run_python(
    source: str,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    memory_mb: int = DEFAULT_MEMORY_MB,
) -> RunResult:
    """Execute `source`; ok means exit code 0 within the time limit."""
    with tempfile.TemporaryDirectory(prefix="nr-sandbox-") as tmp:
        script = Path(tmp) / "main.py"
        script.write_text(NETWORK_GUARD + "\n" + source)
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        preexec = _limits(int(timeout_s) + 1, memory_mb) if os.name == "posix" else None
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(script),
            cwd=tmp, env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            preexec_fn=preexec,
        )  # fmt: skip
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout_s)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return RunResult(ok=False, timed_out=True, error=f"timeout after {timeout_s:g}s")
    out = stdout.decode(errors="replace")[-4000:]
    if proc.returncode == 0:
        return RunResult(ok=True, stdout=out)
    lines = stderr.decode(errors="replace").strip().splitlines()
    return RunResult(
        ok=False, stdout=out, error=lines[-1][:300] if lines else f"exit {proc.returncode}"
    )
