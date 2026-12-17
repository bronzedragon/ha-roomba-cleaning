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
