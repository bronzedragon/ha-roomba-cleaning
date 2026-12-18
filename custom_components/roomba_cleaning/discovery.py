"""Read-only discovery using Home Assistant's entity registry."""
import asyncio
import logging

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import PROVIDER
from .model import classify_options, matches_schedule_id, normalize_plus_rooms, normalize_plus_zones, resolve_native_zones, schedule_marker, stable_key

from .plus_cache import cached_clean_zones
from .migration import reconcile

_LOGGER = logging.getLogger(__name__)
PLUS = "roomba_plus"


async def discover(hass: HomeAssistant, mappings: dict | None = None) -> dict:
    """Build a read-only inventory of supported robots and cleaning targets."""
    registry = er.async_get(hass)
    robots = []
    for vacuum in sorted(registry.entities.values(), key=lambda e: e.entity_id):
        if (
            vacuum.platform not in (PROVIDER, PLUS)
            or not vacuum.entity_id.startswith("vacuum.")
            or vacuum.disabled_by is not None
            or not vacuum.device_id
            or not vacuum.config_entry_id
        ):
            continue
        entry = hass.config_entries.async_get_entry(vacuum.config_entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            continue
        state = hass.states.get(vacuum.entity_id)
        available = state is not None and state.state not in ("unknown", "unavailable")
        robot_key = stable_key(vacuum.config_entry_id, vacuum.unique_id)
        if vacuum.platform == PLUS:
            rooms, unresolved = [], []
            if not hass.services.has_service(PLUS, "get_rooms"):
                unresolved.append("Roomba+ get_rooms is not registered")
            else:
                try:
                    async with asyncio.timeout(10):
                        response = await hass.services.async_call(
                            PLUS, "get_rooms", {"entity_id": vacuum.entity_id},
                            blocking=True, return_response=True,
                        )
                    rooms, unresolved = normalize_plus_rooms(response, robot_key, available)
                except Exception:
                    _LOGGER.debug("Roomba+ room query failed for %s", vacuum.entity_id, exc_info=True)
                    unresolved.append("Roomba+ room query failed; retry on next refresh")
            selectors = []
            for item in er.async_entries_for_device(registry, vacuum.device_id):
                if (
                    item.platform != PLUS
                    or item.config_entry_id != vacuum.config_entry_id
                    or not item.entity_id.startswith("select.")
                    or item.disabled_by is not None
                ):
                    continue
                selection = hass.states.get(item.entity_id)
                if selection is None:
                    if "_cloud_zone_" in item.entity_id:
                        unresolved.append(f"Zone selector has no state: {item.entity_id}")
                    continue
                attrs = selection.attributes
                if not ("segment_type" in attrs or "_cloud_zone_" in item.entity_id):
                    continue
                selectors.append({
                    "entity_id": item.entity_id,
                    "attributes": attrs,
                    "available": selection.state not in ("unknown", "unavailable"),
                })
            zones, zone_issues = normalize_plus_zones(selectors, robot_key, available)
            unresolved.extend(zone_issues)
            cache_status = "not_needed"
            if zones:
                cached, cache_status = cached_clean_zones(entry)
                zones, native_issues = resolve_native_zones(zones, robot_key, cached)
                unresolved.extend(native_issues)
            rooms.extend(zones)
            rooms.sort(key=lambda r: (r["target_type"], r["name"].casefold(), r["key"]))
            robots.append({
                "key": robot_key,
                "provider": PLUS,
                "entity_id": vacuum.entity_id,
                "name": state.name if state else vacuum.name or vacuum.original_name or vacuum.entity_id,
                "available": available,
                "rooms": rooms,
                "physical_room_count": sum(r["target_type"] == "room" for r in rooms),
                "zone_count": len(zones),
                "zone_identity_source_status": cache_status,
                "native_zone_count": sum(z["identity_status"] == "native" for z in zones),
                "unresolved_selectors": unresolved,
                "discovery_status": "incomplete" if unresolved or not rooms else "ok",
            })
            continue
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
            "provider": PROVIDER,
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
    migration_pending = bool(mappings) or any(robot["provider"] == PLUS for robot in robots)
    legacy_rooms = [room for robot in robots if robot["provider"] == PROVIDER for room in robot["rooms"]]
    markers = [schedule_marker(room["key"]) for room in legacy_rooms]
    linked = set()
    for room in legacy_rooms:
        room["provider"] = PROVIDER
        room["provision_allowed"] = not migration_pending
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

    inventory = {"robots": robots}
    schedule_rows = [
        {"entity_id": item.entity_id, "storage_id": item.unique_id,
         "disabled": item.disabled_by is not None}
        for item in schedules
    ]
    linked.update(reconcile(inventory, mappings or {}, schedule_rows))
    return {
        **inventory,
        "schedule_count": len(linked),
        "schedule_provisioning_paused": migration_pending,
        "schedule_migration_pending_count": sum(r["schedule_status"] == "migration_pending" for r in all_rooms),
        "schedule_missing_count": sum(r["schedule_status"] in ("missing", "migration_missing") for r in all_rooms),
        "schedule_conflict_count": sum(r["schedule_status"] == "conflict" for r in all_rooms),
        "robot_count": len(robots),
        "physical_room_count": sum(r.get("target_type") == "room" for r in all_rooms),
        "zone_count": sum(r.get("target_type") == "zone" for r in all_rooms),
        "native_zone_count": sum(r.get("target_type") == "zone" and r.get("identity_status") == "native" for r in all_rooms),
        "provisional_identity_count": sum(r.get("identity_status") == "provisional" for r in all_rooms),
        "room_count": sum(len(robot["rooms"]) for robot in robots),
        "unresolved_count": sum(len(robot["unresolved_selectors"]) for robot in robots),
    }

