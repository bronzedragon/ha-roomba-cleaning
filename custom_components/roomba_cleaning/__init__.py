"""Roomba Cleaning Manager."""
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import InventoryCoordinator

PLATFORMS = [Platform.SENSOR]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Expose the bundled, administrator-operated provisioning card."""
    await hass.http.async_register_static_paths([
        StaticPathConfig(
            "/roomba_cleaning/schedule-card.js",
            str(Path(__file__).parent / "www" / "schedule-card.js"),
            False,
        )
    ])
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the read-only inventory."""
    coordinator = InventoryCoordinator(hass)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the inventory sensor."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
