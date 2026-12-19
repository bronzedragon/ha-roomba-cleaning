"""Periodic read-only inventory updates."""
import logging

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from .migration import MAPPING_DATA
from .automation_import import IMPORT_DATA
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, SCAN_INTERVAL
from .discovery import discover

_LOGGER = logging.getLogger(__name__)


class InventoryCoordinator(DataUpdateCoordinator):
    """Keep robot inventory current without sending device commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL,
            always_update=False,
        )

    async def _async_update_data(self) -> dict:
        inventory = await discover(self.hass, dict(self.entry.data.get(MAPPING_DATA, {})))
        inventory["resource_registration_status"] = self.resource_status
        inventory["automation_import_plan"] = self.entry.data.get(IMPORT_DATA)
        return inventory

