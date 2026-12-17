"""Periodic read-only inventory updates."""
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, SCAN_INTERVAL
from .discovery import discover

_LOGGER = logging.getLogger(__name__)


class InventoryCoordinator(DataUpdateCoordinator):
    """Keep robot inventory current without sending device commands."""

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL,
            always_update=False,
        )

    async def _async_update_data(self) -> dict:
        return await discover(self.hass)
