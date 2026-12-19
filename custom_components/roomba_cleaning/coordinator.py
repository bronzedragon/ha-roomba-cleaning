"""Periodic read-only inventory updates."""
import asyncio
import logging

from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from .migration import MAPPING_DATA
from .automation_import import IMPORT_DATA
from .schedule_management import CONTROL_DATA, control_update
from .schedule_sync import async_sync_schedules
from .commission_service import observe_legacy
from .commissioning import LEGACY_REMOVAL_DATA
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.helpers.storage import Store

from .const import DOMAIN, SCAN_INTERVAL
from .discovery import discover
from .scheduler import CleaningScheduler

_LOGGER = logging.getLogger(__name__)


class InventoryCoordinator(DataUpdateCoordinator):
    """Keep robot inventory current without sending device commands."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.dispatch_lock = asyncio.Lock()
        self.dispatch_attempts = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.commissioning")
        self.scheduler = CleaningScheduler(hass, entry, self)
        super().__init__(
            hass, _LOGGER, name=DOMAIN, update_interval=SCAN_INTERVAL,
            always_update=False,
        )

    async def _async_update_data(self) -> dict:
        inventory = await discover(self.hass, dict(self.entry.data.get(MAPPING_DATA, {})))
        inventory["resource_registration_status"] = self.resource_status
        inventory["automation_import_plan"] = self.entry.data.get(IMPORT_DATA)
        await async_sync_schedules(self.hass, inventory,
                                   dict(self.entry.data.get(CONTROL_DATA, {})),
                                   inventory["automation_import_plan"])
        inventory["legacy_automation_gate"] = observe_legacy(
            self.hass, inventory["automation_import_plan"], self.entry.data.get(LEGACY_REMOVAL_DATA))
        inventory.update(self.scheduler.diagnostics(inventory["legacy_automation_gate"], inventory))
        inventory["manual_commissioning_available"] = not inventory["automatic_execution_armed"]
        return inventory

    async def async_set_controls(self, scope, key=None, **changes):
        """Persist a policy change without editing any schedule or automation."""
        try:
            updated = control_update(self.entry.data.get(CONTROL_DATA, {}), self.data or {},
                                     scope, key, **changes)
        except ValueError as err:
            raise HomeAssistantError(str(err)) from err
        self.hass.config_entries.async_update_entry(
            self.entry, data={**self.entry.data, CONTROL_DATA: updated})
        self.scheduler.reset_window()
        await self.async_request_refresh()

