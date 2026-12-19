"""Read-only native schedule synchronization and persistent policy controls."""
from collections import Counter
from datetime import datetime, time, timedelta, timezone
import math

from .automation_import import DAYS

CONTROL_DATA = "schedule_controls"
DEFAULT_PASSES = 2
DEFAULT_BATTERY = 90


def control_value(controls, scope, key=None):
    """Global opt-in; individual switches default on, independent of the master."""
    if scope == "global":
        return controls.get("global_enabled") is True
    if scope == "robot":
        return controls.get("robots", {}).get(key, True) is True
    return controls.get("targets", {}).get(key, {}).get("enabled", True) is True


def policy_value(controls, key):
    return controls.get("targets", {}).get(key, {})


def control_update(controls, inventory, scope, key=None, **changes):
    """Validate a change against current stable identities; preserve other controls."""
    if scope not in ("global", "robot", "target"):
        raise ValueError("Unknown control scope")
    if not changes or set(changes) - {"enabled", "passes", "battery_above"}:
        raise ValueError("No supported control changes")
    if "enabled" in changes and type(changes["enabled"]) is not bool:
        raise ValueError("Enabled must be a boolean")
    if scope != "target" and set(changes) != {"enabled"}:
        raise ValueError("Only targets support policy overrides")
    if "passes" in changes and changes["passes"] is not None and (
        type(changes["passes"]) is not int or changes["passes"] not in (1, 2)):
        raise ValueError("Passes must be 1, 2 or null (use block/default)")
    if "battery_above" in changes and changes["battery_above"] is not None:
        value = changes["battery_above"]
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value < 100:
            raise ValueError("Battery threshold must be below 100 and at least zero")
    robots = [r for r in inventory.get("robots", []) if r["provider"] == "roomba_plus"]
    if scope == "global" and key is not None:
        raise ValueError("Global scope does not accept a key")
    if scope == "robot" and sum(r["key"] == key for r in robots) != 1:
        raise ValueError("Unknown or ambiguous robot")
    if scope == "target" and sum(
        room["key"] == key and room.get("identity_status") == "native"
        for r in robots for room in r["rooms"]) != 1:
        raise ValueError("Unknown or ambiguous native target")
    result = {**controls, "robots": dict(controls.get("robots", {})),
              "targets": dict(controls.get("targets", {}))}
    if scope == "global":
        result["global_enabled"] = changes["enabled"]
    elif scope == "robot":
        result["robots"][key] = changes["enabled"]
    else:
        target = {**result["targets"].get(key, {})}
        for name, value in changes.items():
            if value is None:
                target.pop(name, None)
            else:
                target[name] = value
        result["targets"][key] = target
    return result


def _clock(value, is_end=False):
    if isinstance(value, time):
        if is_end and value == time.max:
            return "24:00:00"
        if value.tzinfo or value.microsecond:
            raise ValueError("Unexpected time format")
        return value.strftime("%H:%M:%S")
    if is_end and value in ("24:00", "24:00:00", "23:59:59.999999"):
        return "24:00:00"
    if not isinstance(value, str):
        raise ValueError("Unexpected time format")
    clock = time.fromisoformat(value)
    if clock.microsecond or clock.tzinfo:
        raise ValueError("Unexpected time format")
    return clock.strftime("%H:%M:%S")


def normalize_week(value):
    """Validate native schedule data, keeping only documented RCM metadata."""
    if not isinstance(value, dict) or any(not isinstance(value.get(d), list) for d in DAYS):
        raise ValueError("Incomplete weekday response")
    week = {}
    for day in DAYS:
        blocks = []
        for original in value[day]:
            if not isinstance(original, dict):
                raise ValueError("Invalid block")
            start = _clock(original.get("from"))
            end = _clock(original.get("to"), True)
            if start >= end:
                raise ValueError("Invalid block interval")
            data = original.get("data", {})
            if not isinstance(data, dict):
                raise ValueError("Invalid block data")
            metadata = {}
            if "rcm_passes" in data:
                passes = data["rcm_passes"]
                if type(passes) is not int or passes not in (1, 2):
                    raise ValueError("Invalid block pass count")
                metadata["rcm_passes"] = passes
            if "rcm_battery_above" in data:
                threshold = data["rcm_battery_above"]
                if type(threshold) not in (int, float) or not math.isfinite(threshold) or not 0 <= threshold <= 100:
                    raise ValueError("Invalid block battery threshold")
                metadata["rcm_battery_above"] = threshold
            if "rcm_source_id" in data:
                if not isinstance(data["rcm_source_id"], str):
                    raise ValueError("Invalid source ID")
                metadata["rcm_source_id"] = data["rcm_source_id"]
            blocks.append({"from": start, "to": end, "data": metadata})
        blocks.sort(key=lambda block: block["from"])
        if any(a["to"] > b["from"] for a, b in zip(blocks, blocks[1:])):
            raise ValueError("Overlapping native blocks")
        week[day] = blocks
    return week


def next_start(week, now):
    """Next local start; skip nonexistent DST wall times, use first repeated start."""
    future = []
    for offset in range(8):
        date = now.date() + timedelta(days=offset)
        for block in week[DAYS[date.weekday()]]:
            wall = datetime.combine(date, time.fromisoformat(block["from"]))
            candidate = wall.replace(tzinfo=now.tzinfo, fold=0)
            utc = candidate.astimezone(timezone.utc)
            if utc.astimezone(now.tzinfo).replace(tzinfo=None) != wall:
                continue
            if utc > now.astimezone(timezone.utc):
                future.append(utc)
    return min(future).astimezone(now.tzinfo).isoformat() if future else None


def schedule_candidates(inventory):
    """Select one-to-one enabled linked helpers only."""
    pairs = []
    for robot in inventory["robots"]:
        if robot["provider"] != "roomba_plus":
            continue
        for room in robot["rooms"]:
            candidates = room.get("schedule_candidates", [])
            if (room.get("identity_status") == "native" and
                room["schedule_status"] == "migration_linked" and len(candidates) == 1 and
                candidates[0].get("disabled") is False):
                pairs.append((room["key"], candidates[0]["entity_id"]))
    counts = Counter(entity for _, entity in pairs)
    keys = Counter(key for key, _ in pairs)
    return {key: entity for key, entity in pairs if counts[entity] == 1 and keys[key] == 1}


def apply_management(inventory, controls, response, now, import_plan=None):
    """Annotate inventory using current helper content, never write helpers."""
    candidates = schedule_candidates(inventory)
    baseline = {r["target_key"]: r["days"] for r in (import_plan or {}).get("rows", [])}
    response = response if isinstance(response, dict) else {}
    master = control_value(controls, "global")
    inventory["schedule_master_enabled"] = master
    inventory["schedule_defaults"] = {"passes": DEFAULT_PASSES, "battery_above": DEFAULT_BATTERY}
    inventory["cleaning_execution_enabled"] = False
    configured = synced = blocks = invalid = 0
    new_native = []
    upcoming = []
    for robot in inventory["robots"]:
        robot["schedule_enabled"] = control_value(controls, "robot", robot["key"])
        robot["schedule_next_start"] = None
        robot_upcoming = []
        for room in robot["rooms"]:
            key = room["key"]
            prefs = policy_value(controls, key)
            room["schedule_enabled"] = control_value(controls, "target", key)
            permission = master and robot["schedule_enabled"] and room["schedule_enabled"]
            room["schedule_effective_enabled"] = False
            room["schedule_passes_override"] = prefs.get("passes")
            room["schedule_battery_above_override"] = prefs.get("battery_above")
            room["schedule_sync_status"] = "not_linked"
            room["schedule_week"] = None
            room["schedule_next_start"] = None
            room["schedule_block_count"] = None
            room["schedule_import_baseline"] = "not_imported" if key not in baseline else "unknown"
            if key not in candidates:
                status = room.get("schedule_status")
                if room.get("identity_status") == "provisional":
                    room["schedule_sync_status"] = "identity_pending"
                elif status == "migration_pending" and room.get("identity_status") == "native":
                    room["schedule_sync_status"] = "mapping_pending"
                    new_native.append({"key": key, "robot": robot["name"], "target": room["name"]})
                elif status in ("missing", "migration_missing"):
                    room["schedule_sync_status"] = "missing_helper"
                elif status == "conflict":
                    room["schedule_sync_status"] = "conflict"
                elif any(c.get("disabled") for c in room.get("schedule_candidates", [])):
                    room["schedule_sync_status"] = "disabled_helper"
                continue
            entity = candidates[key]
            if entity not in response:
                room["schedule_sync_status"] = "unavailable"
                continue
            try:
                week = normalize_week(response[entity])
                # Effective settings are previewed separately from the provider's data.
                for day in DAYS:
                    for block in week[day]:
                        data = block["data"]
                        block["effective_passes"] = prefs.get("passes", data.get("rcm_passes", DEFAULT_PASSES))
                        block["effective_battery_above"] = prefs.get("battery_above", data.get("rcm_battery_above", DEFAULT_BATTERY))
                if key in baseline:
                    original = {d: [{k: b[k] for k in ("from","to","data")} for b in week[d]] for d in DAYS}
                    room["schedule_import_baseline"] = "unchanged" if original == normalize_week(baseline[key]) else "edited"
            except (TypeError, ValueError, KeyError):
                room["schedule_sync_status"] = "invalid"
                invalid += 1
                continue
            count = sum(len(day) for day in week.values())
            room["schedule_week"] = week
            room["schedule_block_count"] = count
            room["schedule_sync_status"] = "configured" if count else "empty"
            room["schedule_next_start"] = next_start(week, now)
            room["schedule_effective_enabled"] = bool(count) and permission and robot["available"] and room["available"]
            synced += 1
            configured += bool(count)
            blocks += count
            if room["schedule_effective_enabled"] and room["available"] and robot["available"] and room["schedule_next_start"]:
                robot_upcoming.append(room["schedule_next_start"])
        if robot_upcoming:
            robot["schedule_next_start"] = min(robot_upcoming, key=datetime.fromisoformat)
            upcoming.extend(robot_upcoming)
    inventory["schedule_new_native_targets"] = new_native
    inventory["schedule_synced_count"] = synced
    inventory["schedule_configured_count"] = configured
    inventory["schedule_weekly_block_count"] = blocks
    inventory["schedule_invalid_count"] = invalid
    inventory["schedule_unsynced_count"] = len(candidates) - synced
    inventory["schedule_sync_status"] = "complete" if synced == len(candidates) and not invalid else "partial"
    inventory["schedule_next_enabled_start"] = min(upcoming, key=datetime.fromisoformat) if upcoming else None
