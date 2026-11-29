import asyncio
import os
import stat
import tempfile
from pathlib import Path

import pytest

from bridge.hermes_runner import HermesExecutionError, HermesRunner


def _fake_hermes(tmp_path: Path, body: str) -> str:
    """Write a fake `hermes` executable; $USAGE is the --usage-file argument."""
    script = tmp_path / "hermes"
    script.write_text(
        "#!/usr/bin/env bash\n"
        'while [[ $# -gt 0 ]]; do [[ $1 == --usage-file ]] && USAGE=$2; shift; done\n'
        + body
    )
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    return str(script)


def _usage_dirs() -> set[str]:
    return {p for p in os.listdir(tempfile.gettempdir()) if p.startswith("hermes_usage_")}


async def test_success_reads_session_and_cleans_up_usage_file(tmp_path):
    before = _usage_dirs()
    runner = HermesRunner(hermes_bin=_fake_hermes(tmp_path, 'echo \'{"session_id": "s9"}\' > "$USAGE"; echo hallo\n'))
    result = await runner.run("prompt")
    assert result.stdout.strip() == "hallo"
    assert result.session_id == "s9"
    assert _usage_dirs() == before


@pytest.mark.parametrize("content", ["null", "[1, 2]", "\\xff\\xfe"])
async def test_unusable_usage_file_does_not_fail_run(tmp_path, content):
    runner = HermesRunner(hermes_bin=_fake_hermes(tmp_path, f'printf \'{content}\' > "$USAGE"; echo ok\n'))
    result = await runner.run("prompt")
    assert result.stdout.strip() == "ok"
    assert result.usage == {}
    assert result.session_id is None


async def test_nonzero_exit_keeps_output_out_of_message(tmp_path):
    body = "echo private answer; echo 'cannot resume session' >&2; exit 3\n"
    runner = HermesRunner(hermes_bin=_fake_hermes(tmp_path, body))
    with pytest.raises(HermesExecutionError) as exc_info:
        await runner.run("prompt", resume_session_id="old")
    err = exc_info.value
    assert str(err) == "Hermes exited with code 3"
    assert err.returncode == 3
    assert err.resume_failed


async def test_cancel_kills_subprocess(tmp_path):
    pid_file = tmp_path / "pid"
    runner = HermesRunner(hermes_bin=_fake_hermes(tmp_path, f'echo $$ > "{pid_file}"; exec sleep 30\n'), timeout=60)
    task = asyncio.create_task(runner.run("prompt"))
    for _ in range(100):
        if pid_file.exists() and pid_file.read_text().strip():
            break
        await asyncio.sleep(0.05)
    pid = int(pid_file.read_text())
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
