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
