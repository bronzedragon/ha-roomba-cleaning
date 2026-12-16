"""Read-only discovery using Home Assistant's entity registry."""
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import PROVIDER
from .model import classify_options, matches_schedule_id, schedule_marker, stable_key


@callback
def discover(hass: HomeAssistant) -> dict:
    """Build an inventory of Rest980 vacuums and matching room selectors."""
    registry = er.async_get(hass)
    robots = []
    for vacuum in sorted(registry.entities.values(), key=lambda e: e.entity_id):
        if (
            vacuum.platform != PROVIDER
            or not vacuum.entity_id.startswith("vacuum.")
            or vacuum.disabled_by is not None
            or not vacuum.device_id
            or not vacuum.config_entry_id
        ):
            continue
        state = hass.states.get(vacuum.entity_id)
        rooms = []
        unresolved = []
        for selector in er.async_entries_for_device(registry, vacuum.device_id):
            if (
                selector.platform != PROVIDER
                or selector.config_entry_id != vacuum.config_entry_id
                or not selector.entity_id.startswith("select.")
                or selector.disabled_by is not None
            ):
                continue
            selection = hass.states.get(selector.entity_id)
            options = selection.attributes.get("options") if selection else None
            classification = classify_options(options)
            if classification == "other":
                continue
            if classification == "unresolved":
                unresolved.append(selector.entity_id)
                continue
            rooms.append({
                "key": stable_key(selector.config_entry_id, selector.unique_id),
                "entity_id": selector.entity_id,
                "name": selection.name,
                "options": list(options),
                "available": selection.state not in ("unknown", "unavailable"),
            })
        robots.append({
            "key": stable_key(vacuum.config_entry_id, vacuum.unique_id),
            "entity_id": vacuum.entity_id,
            "name": state.name if state else vacuum.name or vacuum.original_name or vacuum.entity_id,
            "available": state is not None and state.state not in ("unknown", "unavailable"),
            "rooms": sorted(rooms, key=lambda room: room["entity_id"]),
            "unresolved_selectors": sorted(unresolved),
        })
    schedules = [
        item for item in registry.entities.values()
        if item.platform == "schedule" and item.entity_id.startswith("schedule.")
    ]
    all_rooms = [room for robot in robots for room in robot["rooms"]]
    markers = [schedule_marker(room["key"]) for room in all_rooms]
    linked = set()
    for room in all_rooms:
        marker = schedule_marker(room["key"])
        candidates = [
            item for item in schedules
            if matches_schedule_id(item.unique_id, room["key"])
        ]
        room["schedule_marker"] = marker
        room["schedule_candidates"] = [
            {"entity_id": item.entity_id, "storage_id": item.unique_id,
             "disabled": item.disabled_by is not None}
            for item in candidates
        ]
        if markers.count(marker) != 1 or len(candidates) > 1:
            room["schedule_status"] = "conflict"
        elif candidates:
            room["schedule_status"] = "linked"
            linked.add(candidates[0].unique_id)
        else:
            room["schedule_status"] = "missing"

    return {
        "schedule_count": len(linked),
        "schedule_missing_count": sum(r["schedule_status"] == "missing" for r in all_rooms),
        "schedule_conflict_count": sum(r["schedule_status"] == "conflict" for r in all_rooms),
        "robot_count": len(robots),
        "room_count": sum(len(robot["rooms"]) for robot in robots),
        "unresolved_count": sum(len(robot["unresolved_selectors"]) for robot in robots),
        "robots": robots,
    }
