"""Read native schedule contents through the supported response action."""
import asyncio
import logging

from homeassistant.util import dt as dt_util

from .schedule_management import apply_management, schedule_candidates

_LOGGER = logging.getLogger(__name__)


async def async_sync_schedules(hass, inventory, controls, import_plan):
    entities = sorted(set(schedule_candidates(inventory).values()))
    response = {}
    if entities and hass.services.has_service("schedule", "get_schedule"):
        try:
            async with asyncio.timeout(10):
                response = await hass.services.async_call(
                    "schedule", "get_schedule", {"entity_id": entities},
                    blocking=True, return_response=True,
                )
        except Exception:
            _LOGGER.debug("Native schedule read failed; will retry", exc_info=True)
    apply_management(inventory, controls, response, dt_util.now(), import_plan)
