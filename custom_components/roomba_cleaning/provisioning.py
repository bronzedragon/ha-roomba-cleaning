"""Conservative schedule-helper provisioning checks (no robot commands)."""
from collections import Counter
import re

MARKER = re.compile(r"(?:^|_)(rcm_[a-f0-9]{20})(?:_[0-9]+)?$")


def apply_gate(inventory, schedules):
    """Enable provisioning only for complete, available, unambiguous inventory."""
    robots = inventory["robots"]
    rooms = [room for robot in robots for room in robot["rooms"]]
    plus = [r for r in robots if r["provider"] == "roomba_plus"]
    markers = Counter(
        marker for room in rooms
        for marker in set(filter(None, (room.get("schedule_marker"),
                                        room.get("native_schedule_marker"))))
    )
    orphaned = [
        entry for entry in schedules
        if (match := MARKER.search(entry["storage_id"]))
        and match.group(1) not in markers
    ]
    reason = "ready"
    if not robots or not rooms:
        reason = "inventory_empty"
    elif any(not r["available"] or not r["rooms"] or r["unresolved_selectors"]
             for r in robots) or any(not room["available"] for room in rooms):
        reason = "inventory_incomplete"
    elif any(count > 1 for count in markers.values()) or any(
            room["schedule_status"] == "conflict" for room in rooms):
        reason = "schedule_conflict"
    elif inventory["migration_orphaned_keys"]:
        reason = "orphaned_mapping"
    elif plus and len(plus) != len(robots):
        reason = "mixed_providers"
    elif plus and any(
            room.get("identity_status") != "native"
            or room["schedule_status"] not in ("migration_missing", "migration_linked")
            or not room.get("native_schedule_marker") or not room.get("legacy_key")
            for room in rooms):
        reason = "migration_pending"
    elif inventory["migration_mapping_count"] and not plus:
        reason = "migrated_provider_unavailable"

    for room in rooms:
        room["provision_allowed"] = reason == "ready" and room["schedule_status"] in (
            "missing", "migration_missing"
        )
        # Prefer the new provider identity for newly created helpers, while
        # continuing to recognize old helper IDs during reconciliation.
        room["creation_marker"] = room.get("native_schedule_marker") or room.get("schedule_marker")

    inventory["schedule_provisioning_paused"] = reason != "ready"
    inventory["schedule_provisioning_reason"] = reason
    inventory["schedule_orphan_candidates"] = orphaned
    inventory["cleaning_execution_enabled"] = False
