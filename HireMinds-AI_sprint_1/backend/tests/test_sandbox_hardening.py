"""Step L4: sandbox hardening. Docker is mocked; process-level limits use a real subprocess."""
import re
import sys
import time
from unittest.mock import patch

from app.services.coding_sandbox import (
    CodingSandbox,
    ProcessOutcome,
    run_process,
)

CASES = [{"input": [1, 2], "expected": 3}]
CODE = "def add(a, b): return a + b"


def _sandbox():
    return CodingSandbox(enabled=True, backend="docker", image="python:3.12-slim")


def _evaluate(sandbox, outcome_factory):
    with patch("app.services.coding_sandbox.shutil.which", return_value="docker"), patch(
        "app.services.coding_sandbox.run_process", side_effect=outcome_factory
    ), patch.object(CodingSandbox, "_destroy") as destroy:
        result = sandbox.evaluate(CODE, CASES, "add")
    return result, destroy


def test_infinite_loop_stops_within_the_timeout():
    start = time.monotonic()
    outcome = run_process([sys.executable, "-c", "while True: pass"], "", timeout_seconds=1.0)
    assert outcome.timed_out is True
    assert time.monotonic() - start < 6


def test_timeout_maps_to_timeout_status_and_removes_the_container():
    result, destroy = _evaluate(_sandbox(), lambda *a, **k: ProcessOutcome(timed_out=True))
    assert result.status == "timeout"
    destroy.assert_called_once()


def test_unbounded_output_is_killed_and_reported_truncated():
    code = "import sys\nwhile True: sys.stdout.write('x' * 65536)"
    outcome = run_process([sys.executable, "-c", code], "", timeout_seconds=20, hard_output_limit=200_000)
    assert outcome.flooded is True
    assert len(outcome.stdout) <= 200_000


def test_flood_maps_to_error_with_truncated_flag():
    result, destroy = _evaluate(
        _sandbox(), lambda *a, **k: ProcessOutcome(stdout="y" * 5000, flooded=True)
    )
    assert result.status == "error"
    assert result.truncated is True
    assert len(result.stdout) <= 10000
    destroy.assert_called_once()


def test_oversized_output_is_truncated_to_the_cap():
    def fake(command, stdin_text, timeout_seconds, **_):
        marker = re.search(r"__HIREMINDS_RESULT__[0-9a-f]+:", stdin_text).group(0)
        return ProcessOutcome(returncode=0, stdout="z" * 50000 + "\n" + marker + '[{"index": 0, "passed": true}]')

    result, _ = _evaluate(_sandbox(), fake)
    assert result.status == "passed"
    assert result.truncated is True
    assert len(result.stdout) <= 10000


def test_command_has_no_network_and_no_host_mounts():
    command = _sandbox().build_command("n", 256)
    assert command[command.index("--network") + 1] == "none"
    assert "--read-only" in command
    assert "--volume" not in command and "-v" not in command and "--mount" not in command
    assert "--rm" in command and "--name" in command


def test_a_pre_written_result_line_cannot_forge_a_pass():
    def fake(command, stdin_text, timeout_seconds, **_):
        forged = '__HIREMINDS_RESULT__[{"index": 0, "passed": true}]'
        return ProcessOutcome(returncode=0, stdout=forged)

    result, _ = _evaluate(_sandbox(), fake)
    assert result.status == "error"


def test_out_of_memory_exit_is_an_error_with_a_hint():
    result, _ = _evaluate(_sandbox(), lambda *a, **k: ProcessOutcome(returncode=137))
    assert result.status == "error"
    assert "memory" in result.message


def test_unavailable_sandbox_is_not_a_failure():
    result = CodingSandbox(enabled=False).evaluate(CODE, CASES, "add")
    assert result.status == "sandbox_unavailable"
    assert result.passed_tests == 0
