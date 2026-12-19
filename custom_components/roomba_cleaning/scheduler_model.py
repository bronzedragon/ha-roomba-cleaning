"""Deterministic local schedule starts and persistent slot accounting."""
from datetime import datetime, time, timedelta, timezone

from .automation_import import DAYS
from .commissioning import select_group

EXECUTION_DATA = "automatic_execution"
ARM_CONFIRMATION = "ENABLE AUTOMATIC CLEANING"
START_GRACE_SECONDS = 30
SUBMISSION_DEADLINE_SECONDS = 45
HISTORY_LIMIT = 256


def slot_key(instant):
    """A local wall-clock start is unique even during the fall-back hour."""
    return instant.strftime("%Y-%m-%dT%H:%M:%S")


def due_starts(inventory, after, now, seen):
    """Return unique unconsumed starts inside a narrow real-time window."""
    after_utc = max(after.astimezone(timezone.utc),
                    now.astimezone(timezone.utc) - timedelta(seconds=START_GRACE_SECONDS))
    now_utc = now.astimezone(timezone.utc)
    found = {}
    # The grace period is short, but can span local midnight.
    for day in {after_utc.astimezone(now.tzinfo).date(), now.date()}:
        for robot in inventory.get("robots", []):
            if robot.get("provider") != "roomba_plus":
                continue
            for target in robot.get("rooms", []):
                if target.get("schedule_sync_status") != "configured":
                    continue
                for block in (target.get("schedule_week") or {}).get(DAYS[day.weekday()], []):
                    wall = datetime.combine(day, time.fromisoformat(block["from"]))
                    candidate = wall.replace(tzinfo=now.tzinfo, fold=0)
                    utc = candidate.astimezone(timezone.utc)
                    # Skip nonexistent spring-forward starts.
                    if utc.astimezone(now.tzinfo).replace(tzinfo=None) != wall:
                        continue
                    if after_utc < utc <= now_utc and slot_key(candidate) not in seen:
                        found[slot_key(candidate)] = candidate
    return sorted(found.values(), key=lambda t: t.astimezone(timezone.utc))


def history_valid(history):
    return isinstance(history, dict) and all(
        isinstance(k, str) and isinstance(v, dict) and v.get("slot") == k
        and isinstance(v.get("groups"), list)
        for k, v in history.items()
    )


def append_slot(history, record):
    """Reserve a slot once, retaining a bounded persistent audit history."""
    if record["slot"] in history:
        raise ValueError("Schedule start already consumed")
    result = dict(sorted(history.items())[-(HISTORY_LIMIT - 1):])
    result[record["slot"]] = record
    return result


def room_group(preview, group):
    """Dispatch only the uniform-pass room format commissioned on real robots."""
    targets = group.get("targets", [])
    if not targets or any(t["target_type"] != "room" for t in targets):
        raise ValueError("zone_or_mixed_target_group_not_commissioned")
    passes = {t["passes"] for t in targets}
    if len(passes) != 1:
        raise ValueError("mixed_pass_group_not_commissioned")
    return select_group(preview, group["entity_id"], [t["name"] for t in targets], next(iter(passes)))


def within_deadline(instant, now):
    age = (now.astimezone(timezone.utc) - instant.astimezone(timezone.utc)).total_seconds()
    return 0 <= age <= SUBMISSION_DEADLINE_SECONDS
