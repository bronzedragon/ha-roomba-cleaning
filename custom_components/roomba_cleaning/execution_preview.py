"""Pure, non-dispatching preview of schedule starts and Roomba+ action proposals."""
from collections import Counter
from datetime import datetime
import math

from .automation_import import DAYS


def parse_at(value, local_tz):
    """Use an explicit offset and convert into Home Assistant's local timezone."""
    if not isinstance(value, str):
        raise ValueError("Provide an ISO timestamp with its UTC offset")
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None or instant.utcoffset() is None or instant.microsecond:
        raise ValueError("Provide an ISO timestamp with its UTC offset and whole seconds")
    return instant.astimezone(local_tz)


def resolve_battery(readings):
    """Require available, agreeing percentage readings; never guess by entity ID."""
    valid = {}
    for entity, raw in sorted(readings.items()):
        try:
            value = float(raw) if not isinstance(raw, bool) else math.nan
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and 0 <= value <= 100:
            valid[entity] = value
    if not valid:
        return {"value": None, "sources": {}, "status": "unknown"}
    if len(set(valid.values())) != 1:
        return {"value": None, "sources": valid, "status": "conflict"}
    return {"value": next(iter(valid.values())), "sources": valid, "status": "ok"}


def _action(robot, targets, services):
    """Construct at most one proposed provider call; no device I/O."""
    maps = {t["map_id"] for t in targets}
    types = {t["target_type"] for t in targets}
    if len(maps) != 1 or None in maps or "" in maps:
        return None, "multiple_or_missing_maps"
    if len(types) != 1 or not types <= {"room", "zone"}:
        return None, "mixed_or_unknown_target_types"
    kind = next(iter(types))
    endpoint = "clean_room" if kind == "room" else "clean_zone"
    if not services.get(endpoint):
        return None, "provider_action_unavailable"
    if any(t["region_id"] is None or t["region_id"] == "" for t in targets):
        return None, "missing_native_region_id"
    if len({t["region_id"] for t in targets}) != len(targets):
        return None, "ambiguous_region_ids"
    passes = {t["passes"] for t in targets}
    if not passes <= {1, 2}:
        return None, "invalid_pass_count"
    data = {}
    if kind == "room":
        # The public room action takes names, not map/region IDs. Refuse
        # ambiguous names across the full robot inventory, not only due rooms.
        names = Counter(r["name"].strip().casefold() for r in robot["rooms"]
                        if r.get("target_type") == "room")
        if any(names[t["name"].strip().casefold()] != 1 for t in targets):
            return None, "ambiguous_room_names"
        if len(passes) == 1:
            data = {"room_name": [t["name"] for t in targets],
                    "two_pass": next(iter(passes)) == 2}
        else:
            data = {"room_passes": [{"name": t["name"], "two_pass": t["passes"] == 2}
                                    for t in targets]}
    else:
        # Public zone IDs do not include a map selector, so only globally
        # unique native zone IDs are suitable for a preview.
        ids = Counter(r.get("region_id") for r in robot["rooms"]
                      if r.get("target_type") == "zone")
        if any(ids[t["region_id"]] != 1 for t in targets):
            return None, "ambiguous_zone_ids"
        if len(passes) != 1:
            return None, "mixed_zone_pass_counts"
        data = {"zone_id": [t["region_id"] for t in targets],
                "two_pass": next(iter(passes)) == 2}
    return {"action": "roomba_plus." + endpoint,
            "target": {"entity_id": robot["entity_id"]}, "data": data}, None


def build_preview(inventory, instant, observed_at, observations, services):
    """Evaluate exact start simulation, independent of real-time schedule state."""
    day = DAYS[instant.weekday()]
    clock = instant.strftime("%H:%M:%S")
    groups = []
    skipped = []
    unsynced = []
    master = inventory.get("schedule_master_enabled") is True
    for robot in inventory["robots"]:
        if robot.get("provider") != "roomba_plus":
            continue
        current = observations.get(robot["key"], {})
        battery = current.get("battery", {"value": None, "sources": {}, "status": "unknown"})
        state = current.get("vacuum_state", "unknown")
        due = []
        for room in robot["rooms"]:
            if room.get("schedule_sync_status") not in ("configured", "empty"):
                unsynced.append({"robot": robot["name"], "target": room["name"],
                                 "status": room.get("schedule_sync_status")})
                continue
            for block in (room.get("schedule_week") or {}).get(day, []):
                if block["from"] != clock:
                    continue
                row = {"key": room["key"], "name": room["name"],
                       "target_type": room.get("target_type"), "map_id": room.get("map_id"),
                       "region_id": room.get("region_id"), "passes": block["effective_passes"],
                       "battery_above": block["effective_battery_above"]}
                if room.get("schedule_enabled") is not True:
                    skipped.append({**row, "robot": robot["name"], "reason": "target_disabled"})
                else:
                    blockers = []
                    if room.get("identity_status") != "native" or not room.get("available"):
                        blockers.append("target_unavailable_or_unresolved")
                    if battery["status"] != "ok":
                        blockers.append("battery_" + battery["status"])
                    elif battery["value"] <= row["battery_above"]:
                        blockers.append("battery_not_above_threshold")
                    row["blockers"] = blockers
                    due.append(row)
        if not due:
            continue
        blockers = []
        if not master:
            blockers.append("master_disabled")
        if robot.get("schedule_enabled") is not True:
            blockers.append("robot_disabled")
        if not robot.get("available"):
            blockers.append("robot_unavailable")
        if robot.get("discovery_status") != "ok":
            blockers.append("discovery_incomplete")
        if inventory.get("schedule_sync_status") != "complete" or unsynced:
            blockers.append("schedule_sync_incomplete")
        if state != "docked":
            blockers.append("robot_not_docked")
        if instant.fold:
            blockers.append("repeated_dst_start")
        if any(t["blockers"] for t in due):
            blockers.append("target_conditions_not_met")
        due.sort(key=lambda t: (t["name"].casefold(), t["key"]))
        action, reason = _action(robot, due, services)
        if reason:
            blockers.append(reason)
        groups.append({"robot": robot["name"], "entity_id": robot["entity_id"],
                       "vacuum_state": state, "battery": battery, "targets": due,
                       "proposed_action": action, "blockers": blockers,
                       "eligible_in_preview": not blockers})
    # Incomplete sync of another robot/target can conceal a competing start.
    if unsynced:
        for group in groups:
            if "schedule_sync_incomplete" not in group["blockers"]:
                group["blockers"].append("schedule_sync_incomplete")
            group["eligible_in_preview"] = False
    return {"dry_run": True, "cleaning_execution_enabled": False,
            "commands_sent": 0, "at": instant.isoformat(),
            "observed_at": observed_at.isoformat(), "master_enabled": master,
            "schedule_sync_status": inventory.get("schedule_sync_status"),
            "due_targets": sum(len(g["targets"]) for g in groups) + len(skipped),
            "group_count": len(groups), "groups": groups,
            "skipped_targets": skipped, "unsynced_targets": unsynced,
            "notes": ["Battery and vacuum state are current observations, not predictions.",
                      "Proposed action is illustrative; installed provider schema and robot behavior are not live-tested.",
                      "Existing independent automations are not checked or changed."]}
