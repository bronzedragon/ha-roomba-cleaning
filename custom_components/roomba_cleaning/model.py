"""Pure discovery helpers."""
import hashlib

PASS_OPTIONS = frozenset({"Don't Clean", "One Pass", "Two Passes"})


def stable_key(provider_entry: str, unique_id: str) -> str:
    """Generate a deterministic identity without exposing provider unique IDs."""
    return hashlib.sha256(
        f"{provider_entry}\x00{unique_id}".encode("utf-8")
    ).hexdigest()


def classify_options(options: object) -> str:
    """Distinguish room selectors from unrelated or unresolved selectors."""
    if not isinstance(options, (list, tuple)) or not options:
        return "unresolved"
    if not all(isinstance(option, str) for option in options):
        return "unresolved"
    return "room" if frozenset(options) == PASS_OPTIONS else "other"

def schedule_marker(room_key: str) -> str:
    """Stable marker used in a native schedule's storage ID."""
    return "rcm_" + room_key[:20]


def matches_schedule_id(storage_id: str, room_key: str) -> bool:
    """Recognize generated storage IDs, including collision suffixes."""
    import re

    return bool(re.search(
        r"(?:^|_)" + re.escape(schedule_marker(room_key)) + r"(?:_[0-9]+)?$",
        storage_id,
    ))


def normalize_plus_rooms(response: object, robot_key: str, available: bool) -> tuple[list, list]:
    """Normalize provider response, rejecting ambiguous or incomplete identities."""
    import json
    from collections import Counter

    if not isinstance(response, dict) or not isinstance(response.get("rooms"), list):
        return [], ["Unexpected get_rooms response"]
    candidates = []
    unresolved = []
    for row in response["rooms"]:
        if not isinstance(row, dict):
            unresolved.append("Invalid room record")
            continue
        name, region_id, map_id = row.get("name"), row.get("id"), row.get("map_id")
        if (not isinstance(name, str) or not name.strip()
            or not isinstance(region_id, (str, int)) or isinstance(region_id, bool)
            or not str(region_id).strip()
            or not isinstance(map_id, (str, int)) or isinstance(map_id, bool)
            or not str(map_id).strip()):
            unresolved.append(f"Incomplete map/region identity: {name or 'unnamed'}")
            continue
        identity = json.dumps([str(map_id), str(region_id)], separators=(",", ":"))
        candidates.append({
            "key": stable_key(robot_key, identity),
            "name": name.strip(),
            "provider": "roomba_plus",
            "region_id": str(region_id),
            "map_id": str(map_id),
            "region_type": row.get("type"),
            "target_type": "room",
            "identity_status": "native",
            "area_name": row.get("area_name"),
            "available": available,
            "schedule_status": "migration_pending",
            "schedule_candidates": [],
            "provision_allowed": False,
        })
    counts = Counter(r["key"] for r in candidates)
    rooms = []
    for room in candidates:
        if counts[room["key"]] != 1:
            unresolved.append(f"Duplicate map/region identity: {room['name']}")
        else:
            rooms.append(room)
    return sorted(rooms, key=lambda r: (r["name"].casefold(), r["key"])), unresolved


def normalize_plus_zones(selectors: list, robot_key: str, available: bool) -> tuple[list, list]:
    """Discover named clean zones without changing selector state.

    The selector's region_id identifies its current selection only.
    Never reuse it for the other options. Provisional keys are deliberately
    separate from native room identities and cannot authorize provisioning.
    """
    import json
    from collections import Counter

    candidates = []
    issues = []
    for selector in selectors:
        attrs = selector["attributes"]
        entity_id = selector["entity_id"]
        map_id = attrs.get("pmap_id")
        options = attrs.get("options")
        types = attrs.get("segment_type")
        parents = attrs.get("zone_room")
        if (not isinstance(map_id, str) or not map_id.strip()
            or not isinstance(options, (list, tuple))
            or not isinstance(types, dict)):
            issues.append(f"Incomplete zone metadata: {entity_id}")
            continue
        if not isinstance(parents, dict):
            parents = {}
        count = 0
        for name in options:
            if not isinstance(name, str) or not name.strip():
                issues.append(f"Invalid zone option: {entity_id}")
                continue
            if types.get(name) != "zone":
                continue
            count += 1
            identity = json.dumps(["zone-name", map_id, name.strip().casefold()],
                                  separators=(",", ":"))
            candidates.append({
                "key": stable_key(robot_key, identity),
                "name": name.strip(),
                "provider": "roomba_plus",
                "target_type": "zone",
                "region_type": "zone",
                "region_id": None,
                "map_id": map_id,
                "map_name": attrs.get("map_name"),
                "parent_room": parents.get(name),
                "area_name": None,
                "identity_status": "provisional",
                "selector_entity_id": entity_id,
                "provider_name": name,
                "available": available and selector.get("available", False),
                "schedule_status": "migration_pending",
                "schedule_candidates": [],
                "provision_allowed": False,
            })
        expected = attrs.get("zone_count")
        if isinstance(expected, int) and expected != count:
            issues.append(f"Zone count mismatch: {entity_id} ({count}/{expected})")
    counts = Counter(row["key"] for row in candidates)
    zones = []
    for row in candidates:
        if counts[row["key"]] != 1:
            issues.append(f"Ambiguous zone name on map: {row['name']}")
        else:
            zones.append(row)
    return sorted(zones, key=lambda row: (row["name"].casefold(), row["key"])), issues


def resolve_native_zones(zones: list, robot_key: str, cached: list) -> tuple[list, list]:
    """Resolve exact visible option names against typed provider cache records.

    A cache record is scoped to one map and contains a native clean-zone ID.
    Missing or ambiguous data keeps the provisional identity. Room keys
    are untouched; native zone keys include a separate type namespace.
    """
    import json
    from collections import Counter

    def valid_id(value):
        return (isinstance(value, (str, int)) and not isinstance(value, bool)
                and bool(str(value).strip()))

    valid = [
        row for row in cached
        if isinstance(row, dict)
        and row.get("type") == "zid"
        and isinstance(row.get("map_id"), str) and row["map_id"]
        and isinstance(row.get("name"), str) and row["name"].strip()
        and valid_id(row.get("id"))
    ]
    id_counts = Counter((row["map_id"], str(row["id"])) for row in valid)
    resolved = []
    issues = []
    for original in zones:
        zone = dict(original)
        candidates = [
            row for row in valid
            if row["map_id"] == zone["map_id"]
            and row["name"] == zone["provider_name"]
        ]
        zone["identity_source"] = "selector_name"
        if (len(candidates) != 1
            or id_counts[(zone["map_id"], str(candidates[0]["id"]))] != 1):
            issues.append(f"Native zone ID unavailable or ambiguous: {zone['name']}")
        else:
            zid = str(candidates[0]["id"])
            identity = json.dumps(["zone", zone["map_id"], zid], separators=(",", ":"))
            zone.update({
                "provisional_key": zone["key"],
                "key": stable_key(robot_key, identity),
                "region_id": zid,
                "identity_status": "native",
                "identity_source": "roomba_plus_cloud_cache",
            })
        resolved.append(zone)
    # Never assign the same native identity to two visible targets.
    counts = Counter(row["key"] for row in resolved)
    for index, row in enumerate(resolved):
        if counts[row["key"]] > 1:
            resolved[index] = dict(zones[index], identity_source="selector_name")
            issues.append(f"Duplicate native zone identity: {row['name']}")
    return resolved, issues
