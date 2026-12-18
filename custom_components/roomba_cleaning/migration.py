"""Explicit, one-to-one Rest980 to Roomba+ migration reconciliation."""
import re
from collections import Counter

from .model import matches_schedule_id, schedule_marker

KEY = re.compile(r"[a-f0-9]{64}\Z")
SELECTOR = re.compile(r"select\.[a-z0-9_]+\Z")
MAPPING_DATA = "legacy_mappings"


def validate_mappings(requested, stored, inventory):
    """Validate a complete batch before returning a new, additive mapping."""
    if not isinstance(requested, list) or not requested:
        raise ValueError("Provide at least one explicit mapping")
    if not isinstance(stored, dict):
        raise ValueError("Stored migration mapping is invalid")
    targets = {}
    legacy = {}
    for robot in inventory["robots"]:
        for room in robot["rooms"]:
            if robot["provider"] == "roomba_plus":
                targets.setdefault(room["key"], []).append((robot, room))
            elif robot["provider"] == "roomba_rest980":
                legacy[room["key"]] = room["entity_id"]
    merged = dict(stored)
    seen = set()
    for row in requested:
        old, new, entity = (row.get(k) for k in
                            ("legacy_key", "target_key", "legacy_entity_id"))
        if not all(isinstance(k, str) and KEY.fullmatch(k) for k in (old, new)):
            raise ValueError("Expected full lowercase 64-character identity keys")
        if not isinstance(entity, str) or not SELECTOR.fullmatch(entity):
            raise ValueError("Expected the original select entity ID")
        if old in seen or old == new or old in targets:
            raise ValueError("Duplicate or invalid legacy identity")
        seen.add(old)
        found = targets.get(new, [])
        if len(found) != 1:
            raise ValueError(f"Target {new} is missing or ambiguous")
        robot, room = found[0]
        if not (robot["available"] and room["available"]
                and room.get("identity_status") == "native"):
            raise ValueError(f"Target {room['name']} is not available with a native identity")
        if old in legacy and legacy[old] != entity:
            raise ValueError("Legacy identity does not match its registered selector")
        value = {"target_key": new, "legacy_entity_id": entity}
        if old in merged and merged[old] != value:
            raise ValueError("Existing mapping differs; no silent remapping is allowed")
        merged[old] = value
    if len({v["target_key"] for v in merged.values()}) != len(merged):
        raise ValueError("A native target cannot have multiple legacy identities")
    if len({v["legacy_entity_id"] for v in merged.values()}) != len(merged):
        raise ValueError("A legacy selector cannot map to multiple targets")
    markers = Counter(schedule_marker(k) for k in set(merged) | set(targets) | set(legacy))
    if any(n > 1 for n in markers.values()):
        raise ValueError("Schedule marker collision; mapping cannot be confirmed")
    return merged


def reconcile(inventory, mappings, schedules):
    """Annotate current targets, never update, create or remove helpers."""
    target_counts = Counter(
        room["key"] for robot in inventory["robots"]
        if robot["provider"] == "roomba_plus" for room in robot["rooms"]
    )
    reverse = {}
    for old, mapping in mappings.items():
        reverse.setdefault(mapping["target_key"], []).append((old, mapping))
    found_keys = set()
    linked = set()
    mapped = 0
    for robot in inventory["robots"]:
        if robot["provider"] != "roomba_plus":
            continue
        for room in robot["rooms"]:
            matches = reverse.get(room["key"], [])
            if not matches or room.get("identity_status") != "native":
                continue
            found_keys.update(old for old, _ in matches)
            if len(matches) != 1 or target_counts[room["key"]] != 1:
                room["schedule_status"] = "conflict"
                continue
            old, mapping = matches[0]
            mapped += 1
            room["legacy_key"] = old
            room["legacy_entity_id"] = mapping["legacy_entity_id"]
            room["schedule_marker"] = schedule_marker(old)
            room["native_schedule_marker"] = schedule_marker(room["key"])
            candidates = [entry for entry in schedules if any(
                matches_schedule_id(entry["storage_id"], key)
                for key in (old, room["key"])
            )]
            room["schedule_candidates"] = candidates
            if len(candidates) > 1:
                room["schedule_status"] = "conflict"
            elif candidates:
                room["schedule_status"] = "migration_linked"
                linked.add(candidates[0]["storage_id"])
            else:
                room["schedule_status"] = "migration_missing"
    inventory["migration_mapping_count"] = len(mappings)
    inventory["migration_mapped_count"] = mapped
    inventory["migration_orphaned_keys"] = sorted(set(mappings) - found_keys)
    return linked
