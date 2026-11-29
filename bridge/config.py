"""Bridge configuration."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path


def _positive_float_env(names: tuple[str, ...], default: str) -> float:
    """Read the first set env var of ``names`` as a finite, positive float."""
    name, raw = next(((n, os.environ[n]) for n in names if n in os.environ), (names[0], default))
    try:
        value = float(raw)
    except ValueError as err:
        raise ValueError(f"{name} must be a number, got {raw!r}") from err
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {raw!r}")
    return value


@dataclass(frozen=True)
class BridgeConfig:
    """Bridge runtime configuration."""

    profile: str
    hermes_bin: str
    hermes_provider: str | None
    hermes_model: str | None
    hermes_toolsets: str | None
    ha_url: str | None
    ha_token: str | None
    ha_ai_provider: str | None
    ha_ai_timeout: float
    timeout: float
    routing_mode: str
    data_dir: Path
    host: str
    port: int
    trace_enabled: bool = False

    @classmethod
    def from_env(cls) -> "BridgeConfig":
        """Load configuration from environment variables."""
        data_dir = Path(os.environ.get("HERMES_DATA_DIR", "data"))
        data_dir.mkdir(parents=True, exist_ok=True)

        return cls(
            profile=os.environ.get("HERMES_PROFILE", "default"),
            hermes_bin=os.environ.get("HERMES_BIN", "hermes"),
            hermes_provider=os.environ.get("HERMES_PROVIDER") or None,
            hermes_model=os.environ.get("HERMES_MODEL") or None,
            hermes_toolsets=os.environ.get("HERMES_TOOLSETS") or None,
            ha_url=os.environ.get("HASS_URL") or os.environ.get("HA_URL") or None,
            ha_token=os.environ.get("HASS_TOKEN") or os.environ.get("HA_TOKEN") or None,
            ha_ai_provider=os.environ.get("HASS_AI_PROVIDER") or os.environ.get("HA_AI_PROVIDER") or None,
            ha_ai_timeout=_positive_float_env(("HASS_AI_TIMEOUT", "HA_AI_TIMEOUT"), "12"),
            timeout=_positive_float_env(("HERMES_TIMEOUT",), "30"),
            routing_mode=os.environ.get("HERMES_ROUTING_MODE", "hermes_only"),
            data_dir=data_dir,
            host=os.environ.get("HERMES_BRIDGE_HOST", "127.0.0.1"),
            port=int(os.environ.get("HERMES_BRIDGE_PORT", "8787")),
            trace_enabled=os.environ.get("HERMES_TRACE", "").strip().lower() in {"1", "true", "yes", "on"},
        )

    @property
    def db_path(self) -> Path:
        """Path to SQLite session store."""
        return self.data_dir / "session_map.sqlite3"

    @property
    def trace_path(self) -> Path:
        """Path to JSONL trace log for end-to-end voice debugging."""
        return self.data_dir / "conversation_traces.jsonl"
