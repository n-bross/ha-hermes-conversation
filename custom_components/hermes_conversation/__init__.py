"""The Hermes Conversation integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .bridge_client import HermesBridgeError
from .coordinator import HermesConversationCoordinator

PLATFORMS: tuple[Platform, ...] = (Platform.CONVERSATION,)
_LOGGER = logging.getLogger(__name__)

HermesConfigEntry = ConfigEntry


async def async_setup_entry(hass: HomeAssistant, entry: HermesConfigEntry) -> bool:
    """Set up Hermes Conversation from a config entry."""
    # Options (timeout, routing mode) override the values entered during setup.
    coordinator = HermesConversationCoordinator(hass, {**entry.data, **entry.options})
    try:
        await coordinator.async_validate()
    except HermesBridgeError as err:
        await coordinator.async_close()
        _LOGGER.error("Failed to reach Hermes bridge: %s", err)
        raise ConfigEntryNotReady(f"Bridge unreachable: {err}") from err
    except BaseException:
        await coordinator.async_close()
        raise

    setattr(entry, "runtime_data", coordinator)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await coordinator.async_close()
        raise
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: HermesConfigEntry) -> None:
    """Reload so changed options take effect."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HermesConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        coordinator: HermesConversationCoordinator | None = getattr(entry, "runtime_data", None)
        if coordinator is not None:
            await coordinator.async_close()
    return unloaded
