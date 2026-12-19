"""Pure preflight checks for a deliberately confirmed, one-time room test."""
from datetime import datetime

CONFIRMATION = "START CLEANING NOW"
COOLDOWN_SECONDS = 300


def legacy_gate(plan, observations):
    """Match imported automation IDs by registry identity or explicit state ID."""
    sources = [s for r in (plan or {}).get("rows", []) for s in r.get("sources", [])]
    ids = [s.get("id") for s in sources]
    if not ids or len(set(ids)) != len(ids) or len(ids) != plan.get("automation_count"):
        return {"ready": False, "status": "import_plan_missing_or_invalid", "rows": []}
    rows = []
    for source in sources:
        matches = [o for o in observations if source["id"] in o["ids"]]
        if len(matches) != 1:
            rows.append({"id": source["id"], "alias": source["alias"],
                         "status": "missing" if not matches else "ambiguous"})
            continue
        observation = matches[0]
        status = "disabled" if observation["state"] == "off" and observation["current"] == 0 else "not_disabled"
        rows.append({"id": source["id"], "alias": source["alias"],
                     "entity_id": observation["entity_id"], "state": observation["state"],
                     "current": observation["current"], "status": status})
    ready = all(r["status"] == "disabled" for r in rows)
    return {"ready": ready, "status": "ready" if ready else "blocked", "rows": rows}


def select_group(preview, robot_entity_id, expected_rooms, expected_passes):
    """Require an exact, enabled, unambiguously identified room-only group."""
    if (type(expected_passes) is not int or expected_passes not in (1, 2)
            or not expected_rooms or len(set(expected_rooms)) != len(expected_rooms)):
        raise ValueError("Specify unique expected room names and one or two passes")
    groups = [g for g in preview.get("groups", []) if g["entity_id"] == robot_entity_id]
    if len(groups) != 1:
        raise ValueError("Selected robot has no unique due group at the reference start")
    group = groups[0]
    if not group.get("eligible_in_preview") or group.get("blockers"):
        raise ValueError("Preview blocked: " + ", ".join(group.get("blockers", [])))
    targets = group["targets"]
    if sorted(t["name"] for t in targets) != sorted(expected_rooms):
        raise ValueError("Scheduled room group changed; preview again")
    if any(t["target_type"] != "room" or t["passes"] != expected_passes or t["blockers"]
           for t in targets):
        raise ValueError("This commissioning action only supports verified rooms with the expected shared pass count")
    proposed = group["proposed_action"]
    if (not proposed or proposed["action"] != "roomba_plus.clean_room"
            or proposed["target"] != {"entity_id": robot_entity_id}
            or proposed["data"] != {"room_name": [t["name"] for t in targets],
                                    "two_pass": expected_passes == 2}):
        raise ValueError("Unexpected provider action; preview again")
    return group


def verify_observation(group, current):
    """Recheck actual battery and docking immediately before submitting."""
    battery = current["battery"]
    if current["vacuum_state"] != "docked":
        raise ValueError("Robot is no longer docked")
    if battery["status"] != "ok" or any(battery["value"] <= t["battery_above"] for t in group["targets"]):
        raise ValueError("Battery must be known and strictly above every target threshold")


def check_cooldown(records, robot_key, now):
    if not isinstance(records, dict):
        raise ValueError("Commissioning attempt history is invalid")
    if robot_key not in records:
        return
    try:
        last = datetime.fromisoformat(records[robot_key]["attempted_at"])
        elapsed = (now - last).total_seconds()
    except (TypeError, ValueError, KeyError) as err:
        raise ValueError("Commissioning attempt history is invalid") from err
    if elapsed < COOLDOWN_SECONDS:
        raise ValueError("A recent commissioning attempt is recorded; inspect the robot and wait five minutes")
