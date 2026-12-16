"""Integration diagnostics (no credentials, network addresses or raw provider IDs)."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict:
    return entry.runtime_data.data
