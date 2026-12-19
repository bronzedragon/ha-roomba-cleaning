"""Best-effort Lovelace resource registration via the loaded collection.

No direct .storage access. The HA collection is internal; unsupported versions
and YAML resource mode fall back to documented manual registration.
"""
import logging
from urllib.parse import urlsplit

_LOGGER = logging.getLogger(__name__)
PATH = "/roomba_cleaning/schedule-card.js"


def resource_plan(items, version):
    """Return a single safe change or a diagnostic status."""
    target = f"{PATH}?v={version}"
    matching = []
    for row in items:
        try:
            url = urlsplit(row.get("url", ""))
        except (TypeError, ValueError):
            continue
        if not url.scheme and not url.netloc and url.path == PATH:
            matching.append(row)
    if len(matching) > 1:
        return "duplicate_resources", None
    if not matching:
        return "create", {"url": target, "res_type": "module"}
    row = matching[0]
    if row.get("type") != "module" or not row.get("id"):
        return "resource_conflict", None
    if row["url"] == target:
        return "current", None
    return "update", (row["id"], {"url": target, "res_type": "module"})


async def async_ensure_resource(hass, version):
    """Register or update the bundled module, without touching other URLs."""
    try:
        from homeassistant.components.lovelace.const import LOVELACE_DATA
        from homeassistant.components.lovelace.resources import ResourceStorageCollection
        data = hass.data.get(LOVELACE_DATA)
        if data is None:
            return "lovelace_unavailable"
        collection = data.resources
        if not isinstance(collection, ResourceStorageCollection):
            return "yaml_manual"
        await collection.async_get_info()
        operation, payload = resource_plan(collection.async_items(), version)
        if operation == "create":
            await collection.async_create_item(payload)
            return "registered"
        if operation == "update":
            await collection.async_update_item(*payload)
            return "updated"
        return operation
    except Exception:
        _LOGGER.warning("Automatic Roomba Cleaning Manager card registration failed; "
                        "use manual resource registration", exc_info=True)
        return "manual_fallback"
