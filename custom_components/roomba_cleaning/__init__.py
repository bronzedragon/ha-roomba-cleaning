"""Roomba Cleaning Manager."""
from pathlib import Path

from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import InventoryCoordinator
from .const import DOMAIN
from .migration_service import SERVICE, register_migration_service
from .import_service import IMPORT_SERVICE, register_import_service
from .control_service import CONTROL_SERVICE, register_control_service
from .resources import async_ensure_resource
from .preview_service import PREVIEW_SERVICE, register_preview_service
from .commission_service import ACK_REMOVAL_SERVICE, COMMISSION_SERVICE, register_commission_service
from .scheduler import ARM_SERVICE, register_scheduler_service
from .const import VERSION

PLATFORMS = [Platform.SENSOR, Platform.SWITCH]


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
    coordinator = InventoryCoordinator(hass, entry)
    coordinator.resource_status = await async_ensure_resource(hass, VERSION)
    await coordinator.scheduler.async_initialize()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    register_migration_service(hass, entry)
    register_import_service(hass, entry)
    register_control_service(hass, entry)
    register_preview_service(hass, entry)
    register_commission_service(hass, entry)
    register_scheduler_service(hass, entry, coordinator.scheduler)
    coordinator.scheduler.start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the inventory sensor."""
    await entry.runtime_data.scheduler.stop()
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.services.async_remove(DOMAIN, SERVICE)
        hass.services.async_remove(DOMAIN, IMPORT_SERVICE)
        hass.services.async_remove(DOMAIN, CONTROL_SERVICE)
        hass.services.async_remove(DOMAIN, PREVIEW_SERVICE)
        hass.services.async_remove(DOMAIN, COMMISSION_SERVICE)
        hass.services.async_remove(DOMAIN, ACK_REMOVAL_SERVICE)
        hass.services.async_remove(DOMAIN, ARM_SERVICE)
    return unloaded

