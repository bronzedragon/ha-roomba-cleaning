"""Administrator-only schedule policy configuration."""
import voluptuous as vol

from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN

CONTROL_SERVICE = "set_schedule_controls"
SCHEMA = vol.Schema({
    vol.Required("scope"): vol.In(("global", "robot", "target")),
    vol.Optional("key"): str,
    vol.Optional("enabled"): bool,
    vol.Optional("passes"): vol.Any(None, 1, 2),
    vol.Optional("battery_above"): vol.Any(None, int, float),
})


def register_control_service(hass, entry):
    async def handle(call):
        user_id = call.context.user_id
        user = await hass.auth.async_get_user(user_id) if user_id else None
        if user is None or not user.is_admin:
            raise HomeAssistantError("An authenticated administrator is required")
        scope = call.data["scope"]
        key = call.data.get("key")
        changes = {k: v for k, v in call.data.items() if k not in ("scope", "key")}
        await entry.runtime_data.async_set_controls(scope, key, **changes)
        return {"scope": scope, "key": key, "saved": changes,
                **entry.runtime_data.scheduler.diagnostics()}

    hass.services.async_register(DOMAIN, CONTROL_SERVICE, handle, schema=SCHEMA,
                                 supports_response=SupportsResponse.OPTIONAL)
