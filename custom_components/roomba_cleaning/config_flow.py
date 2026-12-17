"""Configuration flow for the single discovery manager."""
import voluptuous as vol

from homeassistant import config_entries

from .const import DOMAIN
from .discovery import discover


class RoombaCleaningConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure the discovery and schedule provisioning manager."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(title="Roomba Cleaning Manager", data={})
        inventory = await discover(self.hass)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({}),
            description_placeholders={
                "robots": str(inventory["robot_count"]),
                "rooms": str(inventory["room_count"]),
            },
        )
