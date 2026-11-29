"""Hermes CLI subprocess runner."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)


class HermesRunnerError(Exception):
    """Base runner error."""


class HermesTimeoutError(HermesRunnerError):
    """Hermes process timed out."""


class HermesExecutionError(HermesRunnerError):
    """Hermes process exited with non-zero.

    Raw subprocess output is kept on attributes, not in the message, because the
    message ends up in logs and the output can contain conversation content.
    """

    def __init__(self, returncode: int | None, stderr: str = "") -> None:
        super().__init__(f"Hermes exited with code {returncode}")
        self.returncode = returncode
        self.stderr = stderr

    @property
    def resume_failed(self) -> bool:
        """Whether the failure looks like a failed ``--resume``."""
        return "resume" in self.stderr.lower()


@dataclass(frozen=True)
class HermesResult:
    """Result of a Hermes CLI invocation."""

    stdout: str
    session_id: str | None
    usage: dict[str, Any]


class HermesRunner:
    """Executes the Hermes CLI without shell=True."""

    def __init__(
        self,
        hermes_bin: str = "hermes",
        profile: str = "default",
        provider: str | None = None,
        model: str | None = None,
        toolsets: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        """Initialize runner."""
        self.hermes_bin = hermes_bin
        self.profile = profile
        self.provider = provider
        self.model = model
        self.toolsets = toolsets
        self.timeout = timeout

    def _build_args(
        self, prompt: str, usage_file: Path, resume_session_id: str | None = None
    ) -> list[str]:
        args = [
            self.hermes_bin,
            "-p",
            self.profile,
            "-z",
            prompt,
            "--usage-file",
            str(usage_file),
        ]
        if self.provider:
            args.extend(["--provider", self.provider])
        if self.model:
            args.extend(["-m", self.model])
        if self.toolsets:
            args.extend(["-t", self.toolsets])
        if resume_session_id:
            args.insert(1, "--resume")
            args.insert(2, resume_session_id)
        return args

    async def run(
        self, prompt: str, resume_session_id: str | None = None
    ) -> HermesResult:
        """Run Hermes CLI and parse usage output."""
        with tempfile.TemporaryDirectory(prefix="hermes_usage_") as tmp_dir:
            usage_file = Path(tmp_dir) / "usage.json"
            args = self._build_args(prompt, usage_file, resume_session_id)
            _LOGGER.debug(
                "Running Hermes: bin=%s profile=%s resume=%s prompt_chars=%d",
                self.hermes_bin,
                self.profile,
                bool(resume_session_id),
                len(prompt),
            )

            try:
                proc = await asyncio.create_subprocess_exec(
                    *args,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            except FileNotFoundError as err:
                raise HermesRunnerError(
                    f"Hermes binary not found: {self.hermes_bin}"
                ) from err

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(), timeout=self.timeout
                )
            except TimeoutError as err:
                await self._kill(proc)
                raise HermesTimeoutError(
                    f"Hermes process timed out after {self.timeout}s"
                ) from err
            except asyncio.CancelledError:
                # Don't leave Hermes running (and executing tools) after the request is gone.
                await self._kill(proc)
                raise

            usage = self._read_usage(usage_file)

        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")

        if proc.returncode != 0:
            _LOGGER.error("Hermes exited with code %s", proc.returncode)
            _LOGGER.debug("Hermes stderr (truncated): %s", stderr[-500:])
            raise HermesExecutionError(proc.returncode, stderr)

        session_id = usage.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            session_id = None
        return HermesResult(stdout=stdout, session_id=session_id, usage=usage)

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process) -> None:
        """Kill and reap the child, even if we are being cancelled."""
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
        await asyncio.shield(proc.wait())

    @staticmethod
    def _read_usage(usage_file: Path) -> dict[str, Any]:
        """Parse the optional usage file; unusable metadata never fails a run."""
        if not usage_file.exists():
            return {}
        try:
            usage = json.loads(usage_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as err:
            _LOGGER.warning("Failed to parse usage file: %s", err)
            return {}
        if not isinstance(usage, dict):
            _LOGGER.warning("Ignoring usage file: expected a JSON object")
            return {}
        return usage
