"""Inventory diagnostic sensor."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import InventoryCoordinator


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([InventorySensor(entry.runtime_data, entry.entry_id)])


class InventorySensor(CoordinatorEntity[InventoryCoordinator], SensorEntity):
    """Number of discovered robots and associated room inventory."""

    _attr_name = "Roomba Cleaning Manager Inventory"
    _attr_icon = "mdi:robot-vacuum"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: InventoryCoordinator, entry_id: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry_id}_inventory"

    @property
    def native_value(self) -> int:
        return self.coordinator.data["robot_count"]

    @property
    def extra_state_attributes(self) -> dict:
        return {
            key: value for key, value in self.coordinator.data.items()
            if key != "robot_count"
        }
