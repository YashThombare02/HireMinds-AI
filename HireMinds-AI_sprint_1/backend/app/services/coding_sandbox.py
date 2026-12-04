"""
Secure coding-assessment sandbox.

Security model
--------------
Candidate code is **never** executed inside the FastAPI process. This module
only builds a harness file and asks an external Docker daemon to run it in a
locked-down container.

Default configuration is DISABLED. When disabled, evaluation returns
``sandbox_unavailable`` and the attempt is marked partially evaluated. This is
deliberate: executing untrusted code without a real sandbox would be unsafe.

One container per submission, destroyed afterwards. Docker restrictions applied:
* ``--network none``            no network access
* ``--read-only``               read-only root filesystem
* ``--tmpfs /tmp``              small, non-executable scratch space
* ``--memory`` / ``--memory-swap``  memory cap (swap disabled)
* ``--cpus``                    CPU cap
* ``--pids-limit``              fork-bomb protection
* ``--cap-drop ALL``            drop Linux capabilities
* ``--security-opt no-new-privileges``
* non-root ``--user 65534:65534``
* NO host mounts: the harness (candidate code and tests) is sent on stdin
* a named container, force-removed when the host-side timeout fires or the
  output limit is exceeded, so a killed ``docker run`` client never leaves a
  runaway container behind
* host-side output cap: the process is killed if it floods stdout/stderr

Limitations:
* Access to the Docker socket is effectively root-equivalent. Deploy the API
  with a restricted Docker context / dedicated sandbox host.
* The in-container harness runs in the same process as the candidate's code, so
  a malicious candidate could influence the harness output. The sandbox protects
  the host; it does not make the candidate's score tamper-proof.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)

RESULT_MARKER = "__HIREMINDS_RESULT__"

_HARNESS_TEMPLATE = r'''
import contextlib
import io
import json
import sys

_candidate_code = {candidate_code}
_test_cases = {test_cases}
_function_name = {function_name}

# Capture references before running untrusted code so monkey-patching common
# modules is less likely to corrupt the result channel.
_dumps = json.dumps
_print = print
_StringIO = io.StringIO
_redirect_stdout = contextlib.redirect_stdout


def _safe(value):
    try:
        _dumps(value)
        return value
    except Exception:
        return repr(value)


def _same(actual, expected):
    try:
        return _dumps(_safe(actual), sort_keys=True) == _dumps(_safe(expected), sort_keys=True)
    except Exception:
        return False


def main():
    namespace = {{"__name__": "__candidate__"}}
    captured = _StringIO()
    try:
        with _redirect_stdout(captured):
            exec(compile(_candidate_code, "<candidate>", "exec"), namespace)

        function = namespace.get(_function_name)
        if not callable(function):
            _print({marker} + _dumps({{"fatal": "Function not found: " + _function_name}}))
            return

        results = []
        for index, test_case in enumerate(_test_cases):
            args = test_case.get("input", [])
            if not isinstance(args, list):
                args = [args]
            expected = test_case.get("expected")
            try:
                with _redirect_stdout(captured):
                    actual = function(*args)
                results.append({{
                    "index": index,
                    "passed": _same(actual, expected),
                    "actual": _safe(actual),
                    "expected": _safe(expected),
                }})
            except Exception as exc:
                results.append({{
                    "index": index,
                    "passed": False,
                    "error": repr(exc),
                    "expected": _safe(expected),
                }})

        _print({marker} + _dumps(results))
    except Exception as exc:
        _print({marker} + _dumps({{"fatal": repr(exc)}}))


if __name__ == "__main__":
    main()
'''


@dataclass
class SandboxResult:
    """Outcome of evaluating a coding submission."""

    status: str
    passed_tests: int = 0
    total_tests: int = 0
    details: List[Dict[str, Any]] = field(default_factory=list)
    stdout: str = ""
    stderr: str = ""
    truncated: bool = False
    duration_ms: int = 0
    message: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _unavailable(message: str, total_tests: int = 0) -> SandboxResult:
    return SandboxResult(
        status="sandbox_unavailable",
        total_tests=total_tests,
        message=message,
    )


def build_harness(
    code: str,
    test_cases: List[Dict[str, Any]],
    function_name: str,
    marker: str = RESULT_MARKER,
) -> str:
    """Build the Python harness file. This does not execute anything."""
    return _HARNESS_TEMPLATE.format(
        candidate_code=repr(code),
        test_cases=repr(test_cases),
        function_name=repr(function_name),
        marker=repr(marker),
    )


def _parse_harness_output(stdout: str, marker: str = RESULT_MARKER) -> Optional[Any]:
    """Return the last marker-prefixed JSON payload, if present."""
    payload = None
    for line in stdout.splitlines():
        if line.startswith(marker):
            try:
                payload = json.loads(line[len(marker):])
            except json.JSONDecodeError:
                continue
    return payload


@dataclass
class ProcessOutcome:
    """What the host-side runner observed about the ``docker run`` process."""

    returncode: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    flooded: bool = False


# Hard ceiling on bytes read from the container. The stored/returned output is cut
# much lower (CODE_EXECUTION_MAX_OUTPUT_BYTES); this only protects the host from a
# submission that prints without end.
HARD_OUTPUT_LIMIT_BYTES = 1024 * 1024


def run_process(
    command: List[str],
    stdin_text: str,
    timeout_seconds: float,
    hard_output_limit: int = HARD_OUTPUT_LIMIT_BYTES,
) -> ProcessOutcome:
    """
    Run ``command`` with ``stdin_text`` on stdin, enforcing a wall-clock timeout and
    an output ceiling. The process is killed on either breach. Output is read in
    chunks, never buffered without bound.
    """
    process = subprocess.Popen(  # noqa: S603 - command is built from constants and validated settings
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    buffers = {"out": bytearray(), "err": bytearray()}
    state = {"total": 0, "flooded": False}
    lock = threading.Lock()

    def pump(stream, key: str) -> None:
        try:
            while True:
                chunk = stream.read1(65536)
                if not chunk:
                    return
                with lock:
                    state["total"] += len(chunk)
                    room = hard_output_limit - len(buffers[key])
                    if room > 0:
                        buffers[key].extend(chunk[:room])
                    if state["total"] > hard_output_limit and not state["flooded"]:
                        state["flooded"] = True
                        process.kill()
        except (OSError, ValueError):
            return

    def feed() -> None:
        try:
            process.stdin.write(stdin_text.encode("utf-8"))
            process.stdin.close()
        except (BrokenPipeError, OSError, ValueError):
            pass

    threads = [
        threading.Thread(target=pump, args=(process.stdout, "out"), daemon=True),
        threading.Thread(target=pump, args=(process.stderr, "err"), daemon=True),
        threading.Thread(target=feed, daemon=True),
    ]
    for thread in threads:
        thread.start()

    timed_out = False
    try:
        process.wait(timeout=timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        process.wait()
    for thread in threads:
        thread.join(timeout=2)
    return ProcessOutcome(
        returncode=process.returncode,
        stdout=buffers["out"].decode("utf-8", "replace"),
        stderr=buffers["err"].decode("utf-8", "replace"),
        timed_out=timed_out,
        flooded=state["flooded"],
    )


class CodingSandbox:
    """Docker-backed Python coding sandbox."""

    def __init__(
        self,
        enabled: Optional[bool] = None,
        backend: Optional[str] = None,
        docker_binary: Optional[str] = None,
        image: Optional[str] = None,
    ) -> None:
        self.enabled = settings.CODE_EXECUTION_ENABLED if enabled is None else enabled
        self.backend = (backend or settings.CODE_EXECUTION_BACKEND).lower()
        self.docker_binary = docker_binary or settings.CODE_EXECUTION_DOCKER_BINARY
        self.image = image or settings.CODE_EXECUTION_DOCKER_IMAGE

    def is_available(self) -> bool:
        if not self.enabled or self.backend != "docker":
            return False
        return shutil.which(self.docker_binary) is not None

    # ------------------------------------------------------------------ #
    def build_command(self, name: str, memory_mb: int) -> List[str]:
        """The exact ``docker run`` invocation. Pure: nothing is executed."""
        return [
            self.docker_binary,
            "run",
            "--rm",
            "--name", name,
            "--pull", "never",
            "--interactive",                       # harness arrives on stdin: no host mounts at all
            "--network", "none",
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
            "--memory", f"{memory_mb}m",
            "--memory-swap", f"{memory_mb}m",
            "--cpus", str(settings.CODE_EXECUTION_CPU_LIMIT),
            "--pids-limit", str(settings.CODE_EXECUTION_PIDS_LIMIT),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--ulimit", "nofile=64:64",
            "--user", "65534:65534",
            "--workdir", "/tmp",
            "--env", "PYTHONDONTWRITEBYTECODE=1",
            "--label", "hireminds-sandbox=true",
            self.image,
            "python", "-I", "-B", "-",
        ]

    def _destroy(self, name: str) -> None:
        """Force-remove the container. Safe to call when it is already gone."""
        try:
            subprocess.run(  # noqa: S603
                [self.docker_binary, "rm", "-f", name],
                capture_output=True, timeout=15, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            logger.warning("Could not remove sandbox container %s", name)

    def cleanup_orphans(self) -> int:
        """
        Remove finished or never-started sandbox containers left behind by a crash.
        Returns how many were removed. Run it from a periodic job or at startup.
        """
        if not self.is_available():
            return 0
        removed = 0
        for state in ("exited", "created", "dead"):
            try:
                listed = subprocess.run(  # noqa: S603
                    [self.docker_binary, "ps", "-aq", "--filter", "label=hireminds-sandbox=true",
                     "--filter", f"status={state}"],
                    capture_output=True, text=True, timeout=15, check=False,
                )
            except (OSError, subprocess.SubprocessError):
                return removed
            for container_id in listed.stdout.split():
                self._destroy(container_id)
                removed += 1
        return removed

    # ------------------------------------------------------------------ #
    def evaluate(
        self,
        code: str,
        test_cases: List[Dict[str, Any]],
        function_name: str,
        time_limit_ms: Optional[int] = None,
        memory_limit_mb: Optional[int] = None,
    ) -> SandboxResult:
        """
        Evaluate Python code against test cases in a Docker container.

        Returns ``sandbox_unavailable`` when execution is disabled or Docker is
        not available. Never falls back to in-process execution.
        """
        total_tests = len(test_cases)
        if not self.enabled:
            return _unavailable(
                "Coding execution is disabled (CODE_EXECUTION_ENABLED=false). "
                "The submission was stored but not executed. Configure a secure "
                "Docker sandbox to enable coding evaluation.",
                total_tests,
            )
        if self.backend != "docker":
            return _unavailable(
                f"Unsupported CODE_EXECUTION_BACKEND='{self.backend}'. "
                "Only the Docker sandbox is supported.",
                total_tests,
            )
        if shutil.which(self.docker_binary) is None:
            return _unavailable(
                f"Docker binary '{self.docker_binary}' was not found. "
                "Coding evaluation is unavailable.",
                total_tests,
            )
        if not test_cases:
            return SandboxResult(
                status="error",
                total_tests=0,
                message="The coding question has no test cases.",
            )

        effective_time_ms = max(100, min(
            int(time_limit_ms or settings.CODE_EXECUTION_TIMEOUT_SECONDS * 1000),
            int(settings.CODE_EXECUTION_TIMEOUT_SECONDS * 1000),
        ))
        effective_memory_mb = max(64, min(
            int(memory_limit_mb or settings.CODE_EXECUTION_MEMORY_MB),
            int(settings.CODE_EXECUTION_MEMORY_MB),
        ))

        # A fresh marker per run: candidate code cannot print a pre-written result line.
        marker = f"{RESULT_MARKER}{uuid.uuid4().hex}:"
        harness = build_harness(code, test_cases, function_name, marker=marker)
        name = f"hireminds-sbx-{uuid.uuid4().hex[:16]}"
        command = self.build_command(name, effective_memory_mb)
        timeout_seconds = effective_time_ms / 1000.0 + max(0.0, settings.CODE_EXECUTION_STARTUP_GRACE_SECONDS)
        started = time.monotonic()
        cap = settings.CODE_EXECUTION_MAX_OUTPUT_BYTES

        try:
            outcome = run_process(command, harness, timeout_seconds)
        except OSError as exc:
            logger.warning("Sandbox launch failed: %s", exc)
            return _unavailable("The sandbox process could not be started.", total_tests)
        duration_ms = int((time.monotonic() - started) * 1000)

        if outcome.timed_out or outcome.flooded:
            # Killing the docker client does not stop the container; remove it explicitly.
            self._destroy(name)
        stdout, stderr = outcome.stdout[:cap], outcome.stderr[:cap]
        truncated = len(outcome.stdout) > cap or len(outcome.stderr) > cap or outcome.flooded

        if outcome.timed_out:
            return SandboxResult(
                status="timeout", total_tests=total_tests, duration_ms=duration_ms,
                message=f"Execution exceeded the {effective_time_ms} ms time limit.",
            )
        if outcome.flooded:
            return SandboxResult(
                status="error", total_tests=total_tests, stdout=stdout, stderr=stderr, truncated=True,
                duration_ms=duration_ms,
                message="The program produced too much output and was stopped.",
            )

        if outcome.returncode != 0:
            # Common environment failures are "unavailable", not a candidate failure.
            lowered = stderr.lower()
            if any(
                marker_text in lowered
                for marker_text in (
                    "cannot connect to the docker daemon",
                    "permission denied",
                    "unable to find image",
                    "no such image",
                    "pull access denied",
                )
            ):
                return _unavailable(
                    "The Docker sandbox is not available or the configured image "
                    "is missing. Pull the image and verify Docker permissions.",
                    total_tests,
                )
            hint = " (the memory limit was probably exceeded)" if outcome.returncode == 137 else ""
            return SandboxResult(
                status="error", total_tests=total_tests, stdout=stdout, stderr=stderr, truncated=truncated,
                duration_ms=duration_ms,
                message=f"Sandbox exited with code {outcome.returncode}{hint}.",
            )

        payload = _parse_harness_output(outcome.stdout, marker=marker)
        if payload is None:
            return SandboxResult(
                status="error", total_tests=total_tests, stdout=stdout, stderr=stderr, truncated=truncated,
                duration_ms=duration_ms, message="The sandbox produced no parseable result.",
            )
        if isinstance(payload, dict) and payload.get("fatal"):
            return SandboxResult(
                status="error", total_tests=total_tests, stdout=stdout, stderr=stderr, truncated=truncated,
                duration_ms=duration_ms, message=str(payload["fatal"]),
            )
        if not isinstance(payload, list):
            return SandboxResult(
                status="error", total_tests=total_tests, stdout=stdout, stderr=stderr, truncated=truncated,
                duration_ms=duration_ms, message="The sandbox returned an unexpected result shape.",
            )

        passed = sum(1 for item in payload if isinstance(item, dict) and item.get("passed"))
        status = "passed" if passed == total_tests else "failed"
        return SandboxResult(
            status=status,
            passed_tests=passed,
            total_tests=total_tests,
            details=payload,
            stdout=stdout,
            stderr=stderr,
            truncated=truncated,
            duration_ms=duration_ms,
            message=(
                "All test cases passed."
                if status == "passed"
                else f"{passed} of {total_tests} test cases passed."
            ),
        )
