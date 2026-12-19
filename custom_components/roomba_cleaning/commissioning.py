"""Pure preflight checks for a deliberately confirmed, one-time room test."""
from datetime import datetime

CONFIRMATION = "START CLEANING NOW"
COOLDOWN_SECONDS = 300


LEGACY_REMOVAL_DATA = "legacy_removal_acknowledgement"
REMOVAL_CONFIRMATION = "LEGACY AUTOMATIONS DELETED"
LEGACY_READY_STATES = frozenset(("disabled", "removed_acknowledged"))


def legacy_gate(plan, observations, acknowledgement=None):
    """Match imported IDs against runtime states and registry-only entries.

    Acknowledgement is scoped to one exact import plan and explicit removed IDs.
    It authorizes absence only; it never overrides an observed entity's state.
    """
    sources = [s for r in (plan or {}).get("rows", []) for s in r.get("sources", [])]
    ids = [s.get("id") for s in sources]
    if not ids or len(set(ids)) != len(ids) or len(ids) != plan.get("automation_count"):
        return {"ready": False, "status": "import_plan_missing_or_invalid", "rows": []}
    plan_id = plan.get("id")
    approved = set()
    if (isinstance(acknowledgement, dict) and isinstance(plan_id, str) and plan_id
            and acknowledgement.get("plan_id") == plan_id
            and isinstance(acknowledgement.get("removed_ids"), list)
            and all(isinstance(i, str) for i in acknowledgement["removed_ids"])):
        approved = set(acknowledgement["removed_ids"]) & set(ids)
    rows = []
    for source in sources:
        matches = [o for o in observations if source["id"] in o["ids"]]
        if not matches:
            rows.append({"id": source["id"], "alias": source["alias"],
                         "status": "removed_acknowledged" if source["id"] in approved else "missing"})
            continue
        if len(matches) != 1:
            rows.append({"id": source["id"], "alias": source["alias"], "status": "ambiguous"})
            continue
        observation = matches[0]
        if observation.get("registry_only"):
            status = "registry_only"
        else:
            status = "disabled" if observation["state"] == "off" and observation["current"] == 0 else "not_disabled"
        rows.append({"id": source["id"], "alias": source["alias"],
                     "entity_id": observation["entity_id"], "state": observation["state"],
                     "current": observation["current"], "status": status})
    ready = all(r["status"] in LEGACY_READY_STATES for r in rows)
    return {"ready": ready, "status": "ready" if ready else "blocked",
            "plan_id": plan_id,
            "acknowledged_removed_count": sum(r["status"] == "removed_acknowledged" for r in rows),
            "rows": rows}


def build_removal_acknowledgement(plan, unacknowledged_gate, expected_plan_id, now):
    """Approve only IDs absent from both state and registry, never unavailable IDs."""
    if (not isinstance(plan, dict) or not expected_plan_id
            or plan.get("id") != expected_plan_id
            or unacknowledged_gate.get("plan_id") != expected_plan_id
            or unacknowledged_gate.get("status") not in ("ready", "blocked")):
        raise ValueError("Import plan changed or automation runtime is not ready; inspect the gate")
    rows = unacknowledged_gate["rows"]
    if not rows or len(rows) != plan.get("automation_count"):
        raise ValueError("Import plan or automation observations are incomplete")
    issues = [r["alias"] + ": " + r["status"] for r in rows if r["status"] not in ("missing", "disabled")]
    if issues:
        raise ValueError("Cannot acknowledge removal while legacy entries are unresolved or active: " + ", ".join(issues))
    removed = sorted(r["id"] for r in rows if r["status"] == "missing")
    if not removed:
        raise ValueError("No absent imported legacy automations to acknowledge")
    return {"plan_id": expected_plan_id, "removed_ids": removed, "acknowledged_at": now.isoformat()}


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
