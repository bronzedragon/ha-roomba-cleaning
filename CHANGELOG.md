# Changelog

## 0.2.4
- Add administrator-only preview and explicit confirmation of legacy-to-native identity mappings.
- Persist one-to-one mappings across restarts and recognize old and native helper markers.
- Reject provisional targets and conflicting mappings; flag duplicate helper associations.
- Keep schedule provisioning paused and preserve automations and helpers.

## 0.2.3
- Resolve native Classic Smart Map zone IDs from the existing Roomba+ cache.
- Isolate internal provider compatibility and fail closed on missing or ambiguous data.
- Keep native room keys unchanged and preserve old provisional zone keys.
- Add native zone diagnostics; keep all provisioning paused.

## 0.2.2
- Discover Smart Map clean zones from Roomba+ cloud selector attributes.
- Preserve native room identities and exact provider option strings.
- Expose physical room, zone and provisional identity counts.
- Keep provisional zone identities and all Roomba+ schedule provisioning blocked pending reconciliation.

## 0.2.1
- Add read-only Roomba+ discovery through get_rooms.
- Scope room identities to robot, map and region.
- Pause schedule provisioning during provider migration.
- Preserve existing automations and schedules.

## 0.2.0
- Bundle an administrator-operated native schedule provisioning card.
- Create empty schedule helpers using the authenticated Home Assistant frontend session.
- Associate generated helpers with stable room identities using storage ID markers.
- Report missing and conflicting helpers in inventory.
- Do not update or delete existing helpers or execute cleaning.

## 0.1.0
- Add config flow and read-only Rest980 discovery.
- Group selective-cleaning entities by device and provider entry.
- Expose inventory sensor and integration diagnostics.
- Add deterministic identity and pass-option classification tests.
- No schedule or automation mutations, and no cleaning commands.

