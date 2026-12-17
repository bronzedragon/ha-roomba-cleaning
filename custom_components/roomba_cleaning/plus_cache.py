"""Isolated, read-only compatibility adapter for Roomba+ Classic Smart Maps.

Roomba+ does not currently expose all native zone IDs in public entity
attributes or get_rooms. This adapter consumes only the already-loaded
map cache. It never refreshes the coordinator, writes provider state,
selects a zone, or calls a robot command.
"""
from collections.abc import Mapping


def cached_clean_zones(entry) -> tuple[list, str]:
    """Return minimal typed zone records, or a diagnostic source status."""
    try:
        from custom_components.roomba_plus.const import (
            CONF_SMART_ZONE_ALIASES, CONF_SMART_ZONE_HIDDEN,
        )
        from custom_components.roomba_plus.zone_naming import resolve_zone_name

        runtime = getattr(entry, "runtime_data", None)
        cloud = getattr(runtime, "cloud_coordinator", None)
        data = getattr(cloud, "data", None)
        if getattr(cloud, "last_update_success", False) is not True:
            return [], "cache_not_ready"
        if not isinstance(data, Mapping) or not isinstance(data.get("pmaps"), list):
            return [], "unsupported_cache"
        options = entry.options
        aliases = options.get(CONF_SMART_ZONE_ALIASES) or {}
        hidden = options.get(CONF_SMART_ZONE_HIDDEN) or []
        local = options.get("smart_zone_data") or {}
        labels = options.get("smart_zone_labels") or {}
        if not all(isinstance(item, Mapping) for item in (aliases, local, labels)):
            return [], "unsupported_names"
        if not isinstance(hidden, (list, tuple, set)):
            return [], "unsupported_names"

        records = []
        for pmap in data["pmaps"]:
            if not isinstance(pmap, Mapping):
                return [], "unsupported_cache"
            details = pmap.get("active_pmapv_details") or {}
            if not isinstance(details, Mapping):
                return [], "unsupported_cache"
            version = details.get("active_pmapv") or {}
            if not isinstance(version, Mapping):
                return [], "unsupported_cache"
            map_id = version.get("pmap_id")
            raw = details.get("zones") or []
            if not isinstance(raw, list):
                return [], "unsupported_cache"
            if not raw:
                continue
            if not isinstance(map_id, str) or not map_id.strip():
                return [], "unsupported_cache"
            for zone in raw:
                if not isinstance(zone, Mapping):
                    return [], "unsupported_cache"
                first, second = zone.get("zone_id"), zone.get("id")
                if first is not None and second is not None and str(first) != str(second):
                    return [], "ambiguous_zone_id"
                value = first if first is not None else second
                if (not isinstance(value, (str, int)) or isinstance(value, bool)
                    or not str(value).strip()):
                    return [], "invalid_zone_id"
                zid = str(value)
                if zid in hidden:
                    continue
                local_row = local.get(zid) or {}
                if not isinstance(local_row, Mapping):
                    return [], "unsupported_names"
                name = resolve_zone_name(zid, aliases, zone.get("name"),
                                         local_row.get("name"), labels)
                if not isinstance(name, str) or not name.strip():
                    return [], "unsupported_names"
                records.append({"map_id": map_id, "id": zid, "name": name, "type": "zid"})
        return records, "available"
    except (ImportError, AttributeError, TypeError, ValueError, KeyError):
        return [], "unsupported_provider"
