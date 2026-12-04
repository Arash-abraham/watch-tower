"""Tool adapter interface for the Recon Automation Engine.

Every adapter is independent from workflow logic and satisfies the
same contract:

* availability detection (binary on PATH or internal provider),
* version detection where the tool supports it,
* configuration validation,
* structured input/output (records, never raw shell strings),
* execution timeout and safe cancellation,
* output caps and per-tool resource limits,
* argument-array subprocess invocation (never shell, never
  user-controlled paths — the binary name is a constant per adapter),
* secret redaction in error output.

Adapters never touch the database; audit logging happens in the
step executor so every tool execution is attributable to a run/step.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import io
import signal
import subprocess
import time
from abc import ABC, abstractmethod

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_OUTPUT_BYTES = 4 * 1024 * 1024  # 4 MiB hard cap on captured stdout
KILL_GRACE_SECONDS = 3.0

STATUS_SUCCESS = "SUCCESS"
STATUS_UNAVAILABLE = "UNAVAILABLE"
STATUS_ERROR = "ERROR"
STATUS_TIMEOUT = "TIMEOUT"
STATUS_CANCELLED = "CANCELLED"
STATUS_DENIED = "DENIED"

_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|secret|password|authorization)\s*[=:]\s*\S+"),
    re.compile(r"(?i)(Bearer|Basic)\s+[A-Za-z0-9._\-+/=]{8,}"),
)


def redact(text: str) -> str:
    cleaned = text or ""
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub(lambda m: m.group(0).split("=" if "=" in m.group(0) else ":")[0] + "=[redacted]", cleaned)
    return cleaned


class AdapterResult:
    def __init__(self, tool: str, *, status: str, records=None, errors=None,
                 truncated: bool = False, exit_code: int | None = None,
                 duration_ms: int = 0, stderr_excerpt: str = ""):
        self.tool = tool
        self.status = status
        self.records = list(records or [])
        self.errors = list(errors or [])
        self.truncated = truncated
        self.exit_code = exit_code
        self.duration_ms = duration_ms
        self.stderr_excerpt = redact((stderr_excerpt or "")[:500])

    def as_dict(self) -> dict:
        return {
            "tool": self.tool,
            "status": self.status,
            "record_count": len(self.records),
            "errors": self.errors,
            "truncated": self.truncated,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
        }


class ToolAdapter(ABC):
    name: str = ""
    operation_type: str = "passive"     # "passive" | "active"
    binary: str = ""                    # empty for internal adapters
    default_timeout: int = DEFAULT_TIMEOUT_SECONDS
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES
    version_args: tuple[str, ...] = ("-version",)
    version_pattern: re.Pattern = re.compile(r"(v?\d+\.\d+[\w.\-]*)")

    # -- contract ---------------------------------------------------------
    def is_internal(self) -> bool:
        return not self.binary

    def check_available(self) -> dict:
        if self.is_internal():
            return {"tool": self.name, "installed": True, "version": None,
                    "detail": "internal adapter (always available)"}
        path = shutil.which(self.binary)
        if not path:
            return {"tool": self.name, "installed": False, "version": None,
                    "detail": f"{self.binary} not found on PATH"}
        version = self.get_version()
        return {"tool": self.name, "installed": True, "version": version,
                "path": path,
                "detail": "ok" if version else "installed (version unknown)"}

    def get_version(self) -> str | None:
        if self.is_internal():
            return None
        try:
            result = subprocess.run(
                [self.binary, *self.version_args],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=15, check=False,
            )
            output = (result.stdout or "") + "\n" + (result.stderr or "")
        except (subprocess.TimeoutExpired, OSError):
            return None
        match = self.version_pattern.search(output)
        if not match:
            return None
        version = match.group(1)
        return version[1:] if version.startswith("v") else version

    def validate_config(self, config: dict | None) -> list[str]:
        """Return a list of configuration problems (empty = valid)."""
        config = config or {}
        errors = []
        timeout = config.get("timeout_seconds")
        if timeout is not None:
            if not isinstance(timeout, (int, float)) or timeout <= 0 or timeout > 3600:
                errors.append("timeout_seconds must be between 1 and 3600")
        return errors

    @abstractmethod
    def build_command(self, inputs: dict, config: dict) -> tuple[list[str], bytes | None]:
        """Return (argv, stdin_bytes_or_None). argv[0] is the binary constant."""

    @abstractmethod
    def parse_output(self, output: bytes) -> tuple[list[dict], list[str]]:
        """Parse raw stdout into normalized records + parse errors."""

    # -- execution ---------------------------------------------------------
    def run(self, inputs: dict, *, config: dict | None = None, policy: dict | None = None,
            timeout: int | None = None, cancel_check=None,
            on_pid=None, max_targets: int | None = None) -> AdapterResult:
        config = config or {}
        policy = policy or {}
        started = time.monotonic()
        availability = self.check_available()
        if not availability.get("installed"):
            return AdapterResult(self.name, status=STATUS_UNAVAILABLE,
                                 errors=[availability.get("detail", "tool unavailable")])
        config_errors = self.validate_config(config)
        if config_errors:
            return AdapterResult(self.name, status=STATUS_DENIED, errors=config_errors)

        argv, stdin_data = self.build_command(inputs, config)
        if not argv or argv[0] != (self.binary or argv[0]):
            return AdapterResult(self.name, status=STATUS_DENIED,
                                 errors=["adapter produced an invalid command"])
        forbidden = [part for part in argv if isinstance(part, str)
                     and ("\x00" in part or "\n" in part)]
        if forbidden:
            return AdapterResult(self.name, status=STATUS_DENIED,
                                 errors=["command contains illegal characters"])

        limit = int(timeout or config.get("timeout_seconds") or self.default_timeout)
        limit = max(1, min(limit, int(policy.get("max_workflow_duration_seconds", 3600))))

        try:
            process = subprocess.Popen(  # noqa: S603 - argv array, never shell
                argv,
                stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,   # own process group → clean cancellation
            )
        except OSError as exc:
            return AdapterResult(self.name, status=STATUS_ERROR,
                                 errors=[f"failed to start {self.binary}: {exc}"])

        if on_pid is not None:
            try:
                on_pid(process.pid)
            except Exception:  # noqa: BLE001 - PID tracking is best effort
                pass

        status, stdout, stderr, truncated = self._pump(
            process, limit, stdin_data, cancel_check,
            self.max_output_bytes,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        if status == STATUS_CANCELLED:
            return AdapterResult(self.name, status=STATUS_CANCELLED,
                                 errors=["execution cancelled"], duration_ms=duration_ms)
        if status == STATUS_TIMEOUT:
            return AdapterResult(self.name, status=STATUS_TIMEOUT,
                                 errors=[f"exceeded timeout of {limit}s"],
                                 duration_ms=duration_ms)
        records, errors = self.parse_output(stdout)
        if process.returncode not in (0, None):
            errors.append(f"exited with code {process.returncode}")
        status = STATUS_SUCCESS if not errors else (STATUS_SUCCESS if records else STATUS_ERROR)
        if truncated:
            errors.append(f"output truncated at {self.max_output_bytes} bytes")
        return AdapterResult(self.name, status=status, records=records, errors=errors,
                             truncated=truncated, exit_code=process.returncode,
                             duration_ms=duration_ms,
                             stderr_excerpt=stderr.decode("utf-8", "replace") if stderr else "")

    def _pump(self, process, timeout: int, stdin_data, cancel_check, max_bytes: int):
        """Read output with hard caps, timeout and cooperative cancellation."""
        if stdin_data is not None and process.stdin is not None:
            try:
                process.stdin.write(stdin_data)
                process.stdin.close()
            except OSError:
                pass

        stdout_chunks: list[bytes] = []
        stderr_chunks: list[bytes] = []
        stdout_size = 0
        truncated = False
        deadline = time.monotonic() + timeout
        assert process.stdout is not None and process.stderr is not None
        try:
            process.stdout.flush()
            process.stderr.flush()
        except Exception:  # noqa: BLE001 - best effort
            pass
        try:
            os.set_blocking(process.stdout.fileno(), False)
            os.set_blocking(process.stderr.fileno(), False)
        except (OSError, io.UnsupportedOperation, AttributeError):
            pass

        while True:
            if cancel_check is not None and cancel_check():
                self._terminate(process)
                return STATUS_CANCELLED, b"".join(stdout_chunks), b"".join(stderr_chunks), truncated
            if time.monotonic() > deadline:
                self._terminate(process)
                return STATUS_TIMEOUT, b"".join(stdout_chunks), b"".join(stderr_chunks), truncated
            read_out = process.stdout.read() or b""
            read_err = process.stderr.read() or b""
            if read_out:
                stdout_size += len(read_out)
                if stdout_size <= max_bytes:
                    stdout_chunks.append(read_out)
                else:
                    truncated = True
            if read_err:
                stderr_chunks.append(read_err[:65536])
            if process.poll() is not None:
                # drain remaining
                remaining_out = process.stdout.read() or b""
                remaining_err = process.stderr.read() or b""
                if remaining_out:
                    stdout_size += len(remaining_out)
                    if stdout_size <= max_bytes:
                        stdout_chunks.append(remaining_out)
                    else:
                        truncated = True
                stderr_chunks.append(remaining_err[:65536])
                break
            if not read_out and not read_err:
                time.sleep(0.02)
        return "OK", b"".join(stdout_chunks), b"".join(stderr_chunks), truncated

    @staticmethod
    def _terminate(process) -> None:
        try:
            if hasattr(os, "killpg"):
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
        except (ProcessLookupError, PermissionError, OSError):
            return
        try:
            process.wait(timeout=KILL_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            try:
                if hasattr(os, "killpg"):
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except (ProcessLookupError, PermissionError, OSError):
                pass
