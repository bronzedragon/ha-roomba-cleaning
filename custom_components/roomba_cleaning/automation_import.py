"""Strict importer for the legacy Rest980 time-triggered cleaning routine."""
from datetime import datetime, timedelta
import hashlib
import json

IMPORT_DATA = "automation_import_plan"
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
WEEKDAYS = {day[:3]: day for day in DAYS}
OPTIONS = {"One Pass": 1, "Two Passes": 2}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _source_call(action, service, target, data):
    require(isinstance(action, dict) and set(action) <= {"action", "target", "data", "metadata"}
            and action.get("action") == service and action.get("target") == target
            and action.get("data", {}) == data and not action.get("metadata"),
            f"Unsupported {service} action")


def build_plan(automations, bindings, inventory):
    """Return a deterministic plan; never write anything or execute an automation."""
    require(isinstance(automations, list) and automations, "Supply automation configurations")
    require(isinstance(bindings, dict), "Supply explicit legacy robot bindings")
    require(inventory.get("schedule_provisioning_paused") is False,
            "Provisioning must be ready before importing")
    index = {}
    for robot in inventory["robots"]:
        if robot["provider"] != "roomba_plus":
            continue
        for room in robot["rooms"]:
            old = room.get("legacy_entity_id")
            if old:
                require(old not in index, "Ambiguous legacy selector")
                index[old] = (robot, room)

    rows = {}
    source_ids = set()
    for item in automations:
        require(isinstance(item, dict) and set(item) <= {
            "id", "alias", "description", "triggers", "conditions", "actions", "mode"
        }, "Unsupported automation structure")
        source_id = item.get("id")
        alias = item.get("alias")
        require(isinstance(source_id, str) and source_id and source_id not in source_ids,
                "Each automation must have a unique string ID")
        source_ids.add(source_id)
        require(isinstance(alias, str) and alias and item.get("mode", "single") == "single",
                "Expected a named single-mode automation")
        triggers, conditions, actions = (item.get(k) for k in ("triggers", "conditions", "actions"))
        require(isinstance(triggers, list) and len(triggers) == 1
                and isinstance(conditions, list) and len(conditions) == 1
                and isinstance(actions, list) and len(actions) == 3,
                f"{alias}: expected one trigger, one condition and three actions")
        trigger = triggers[0]
        require(isinstance(trigger, dict) and set(trigger) == {"trigger", "at", "weekday"}
                and trigger["trigger"] == "time", f"{alias}: unsupported trigger")
        try:
            start = datetime.strptime(trigger["at"], "%H:%M:%S")
        except (TypeError, ValueError):
            raise ValueError(f"{alias}: expected HH:MM:SS time") from None
        require(start.second == 0, f"{alias}: sub-minute triggers are unsupported")
        end = start + timedelta(minutes=1)
        require(end.date() == start.date(), f"{alias}: midnight-crossing blocks unsupported")
        weekdays = trigger["weekday"]
        require(isinstance(weekdays, list) and weekdays and
                all(isinstance(d, str) and d in WEEKDAYS for d in weekdays)
                and len(set(weekdays)) == len(weekdays), f"{alias}: invalid weekdays")

        require(isinstance(actions[0], dict), f"{alias}: invalid selector action")
        target = actions[0].get("target")
        require(isinstance(target, dict) and set(target) == {"entity_id"}
                and isinstance(target["entity_id"], str), f"{alias}: expected one legacy selector")
        selector = target["entity_id"]
        data = actions[0].get("data")
        require(isinstance(data, dict) and set(data) == {"option"}
                and isinstance(data["option"], str) and data["option"] in OPTIONS,
                f"{alias}: unsupported cleaning passes")
        _source_call(actions[0], "select.select_option", target, data)
        _source_call(actions[2], "select.select_option", target, {"option": "Don't Clean"})
        require(selector in index, f"{alias}: unmapped legacy selector")
        robot, room = index[selector]
        binding = bindings.get(robot["entity_id"])
        require(isinstance(binding, dict), f"{alias}: missing legacy robot binding")
        require(isinstance(actions[1], dict), f"{alias}: invalid vacuum action")
        old_target = actions[1].get("target")
        allowed = [{"entity_id": binding["vacuum_entity_id"]}] if binding.get("vacuum_entity_id") else []
        if binding.get("device_id"):
            allowed.append({"device_id": binding["device_id"]})
        require(old_target in allowed, f"{alias}: vacuum target does not match legacy robot")
        _source_call(actions[1], "vacuum.start", old_target, {})

        condition = conditions[0]
        require(isinstance(condition, dict), f"{alias}: invalid battery condition")
        above = condition.get("above")
        require(type(above) in (int, float) and 0 <= above <= 100,
                f"{alias}: invalid battery threshold")
        if condition.get("condition") == "numeric_state":
            require(set(condition) == {"condition", "entity_id", "above"}
                    and binding.get("battery_entity_id")
                    and condition["entity_id"] == binding["battery_entity_id"],
                    f"{alias}: battery sensor does not match binding")
        else:
            require(set(condition) == {"condition", "type", "device_id", "entity_id", "domain", "above"}
                    and condition["condition"] == "device" and condition["type"] == "is_value"
                    and condition["domain"] == "sensor" and binding.get("device_id")
                    and binding.get("battery_registry_id")
                    and condition["device_id"] == binding["device_id"]
                    and condition["entity_id"] == binding["battery_registry_id"],
                    f"{alias}: unsupported or mismatched device battery condition")
        candidates = room.get("schedule_candidates", [])
        require(room.get("available") and room.get("identity_status") == "native"
                and room["schedule_status"] == "migration_linked" and len(candidates) == 1
                and candidates[0].get("disabled") is False,
                f"{alias}: target must have one enabled, linked native helper")
        key = room["key"]
        row = rows.setdefault(key, {
            "target_key": key, "robot": robot["name"], "target": room["name"],
            "storage_id": candidates[0]["storage_id"],
            "schedule_entity_id": candidates[0]["entity_id"],
            "sources": [], "days": {d: [] for d in DAYS},
        })
        row["sources"].append({"id": source_id, "alias": alias})
        for day in weekdays:
            block = {"from": start.strftime("%H:%M:%S"), "to": end.strftime("%H:%M:%S"),
                     "data": {"rcm_passes": OPTIONS[data["option"]], "rcm_battery_above": above,
                              "rcm_source_id": source_id}}
            row["days"][WEEKDAYS[day]].append(block)

    for row in rows.values():
        for blocks in row["days"].values():
            blocks.sort(key=lambda b: b["from"])
            require(all(a["to"] < b["from"] for a, b in zip(blocks, blocks[1:])),
                    f"{row['target']}: adjacent or overlapping import blocks")
        row["sources"].sort(key=lambda source: source["id"])
    result = sorted(rows.values(), key=lambda row: row["target_key"])
    require(len({row["storage_id"] for row in result}) == len(result),
            "Two targets share the same schedule helper")
    fingerprint = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":"),
                                            allow_nan=False).encode()).hexdigest()
    return {"id": fingerprint, "automation_count": len(source_ids),
            "helper_count": len(result), "block_count": sum(len(b) for row in result for b in row["days"].values()),
            "rows": result}
