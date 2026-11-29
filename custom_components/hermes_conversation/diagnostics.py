"""Diagnostics for Hermes Conversation integration."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import CONF_ROUTING_MODE, DEFAULT_ROUTING_MODE
from .coordinator import HermesConversationCoordinator


async def async_get_config_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    coordinator: HermesConversationCoordinator = getattr(entry, "runtime_data")
    return {
        "bridge_url": _redact_url(coordinator.bridge_url),
        "profile": coordinator.profile,
        "timeout": coordinator.timeout,
        "routing_mode": entry.options.get(
            CONF_ROUTING_MODE, entry.data.get(CONF_ROUTING_MODE, DEFAULT_ROUTING_MODE)
        ),
        "authenticated": bool(coordinator.bridge_token),
    }


def _redact_url(url: str) -> str:
    """Keep only scheme, host and port so embedded credentials/paths never leak."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        return "**REDACTED**"
    if not parts.scheme or not host:
        return "**REDACTED**"
    if ":" in host:
        host = f"[{host}]"
    return f"{parts.scheme}://{host}{port}"
