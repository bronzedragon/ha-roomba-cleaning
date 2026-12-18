# Roomba Cleaning Manager

Read-only companion integration for [Roomba Rest980](https://github.com/ia74/roomba_rest980).

## v0.1.0 — Discovery preview

Discovers registered Rest980 vacuum entities and their associated selective-cleaning entities. No robot commands, schedule creation, or automation changes are performed.

### Installation

In HACS, add `https://github.com/bronzedragon/ha-roomba-cleaning` as a custom repository of category Integration. Download the development/default branch if no release is published. Restart Home Assistant, then go to Settings > Devices & services > Add integration > Roomba Cleaning Manager.

Alternatively, copy `custom_components/roomba_cleaning` into your Home Assistant configuration directory and restart.

### Diagnostics

The integration creates a diagnostic sensor named Roomba Cleaning Manager Inventory. Its state is the number of discovered robots; attributes list robots, room selectors, pass options and availability. The inventory refreshes every 30 seconds. Download integration diagnostics for the same read-only inventory.

Room identity is derived from the provider config-entry ID and registry unique ID, not from the current entity ID or display name. Identity remains stable across entity renames, provided Rest980 preserves its registry unique ID. Recreated provider entries or changed map identifiers may require reconciliation in a later release.

A selector qualifies when its advertised options exactly match Don't Clean, One Pass, Two Passes. A registered selector with missing state/options is reported as unresolved, not silently assumed to be a room. Other select entities are excluded. Selectors must belong to the same Rest980 device and config entry as the vacuum.

### Acceptance

Check that your installation discovers the expected robots and room counts and that no existing automations or schedules change. This development build requires runtime validation on Home Assistant.

### Roadmap

- 0.2: Storage-backed native schedule provisioning, compatibility checks and explicit opt-in.
- 0.3: Preview existing automation imports.
- 0.4: Room/schedule reconciliation without overwriting user edits.
- 0.5: Validated cleaning actions.
- 0.6: Independent queues and simultaneous job consolidation.
- 0.7: Schedule visualization.

## v0.2.0 — Native helper provisioning preview

After updating and restarting Home Assistant, enable Advanced Mode in your profile if necessary. Add this dashboard resource (Settings > Dashboards > Resources):

- URL: `/roomba_cleaning/schedule-card.js?v=0.2.0`
- Type: JavaScript module

Add a manual card:

```yaml
type: custom:roomba-cleaning-schedule-card
entity: sensor.roomba_cleaning_manager_inventory
```

As an administrator, click Refresh, then Create missing schedules and confirm. Use one browser session at a time. The card invokes the authenticated native schedule/list and schedule/create commands; no tokens are collected, no private storage files are modified, and existing schedules are never updated or deleted. New schedules are empty. Use the native Helpers screen to set time blocks.

The generated helper name has a deterministic `rcm_<20 hex characters>` marker. The marker becomes part of the native storage ID; display-name and entity-ID changes normally leave that ID intact. The inventory associates helpers using the storage ID through the entity registry. The card verifies existence against the native storage collection, flags ambiguous matches, and skips unavailable rooms. A deleted helper can be recreated empty after explicit confirmation. Older manually created schedules without a marker are not automatically adopted; review these before provisioning. A provider identity change or removal can leave an orphan helper; no automatic deletion is performed.

The inventory adds schedule_count, schedule_missing_count, schedule_conflict_count and per-room schedule_status, schedule_marker, schedule_candidates. Registry status is advisory; the card checks the actual storage collection. Refresh the inventory after changes (normally within 30 seconds).

This preview requires administrator-initiated provisioning, not unattended background creation. Native schedule APIs and the static-resource registration require runtime compatibility testing. Simultaneous provisioning in different sessions is not supported; any duplicate markers are reported as conflicts rather than deleted. Automatic label copying, adoption of existing helpers, automation import and cleaning execution are future milestones.

## v0.2.1 — Roomba+ discovery

Uses the read-only `roomba_plus.get_rooms` response action for loaded vacuum entries. Room identity uses the robot registry identity plus map ID and region ID. Missing or duplicate identities are unresolved; no name-based fallback is used. The inventory does not necessarily cover every map. No cleaning commands are sent. Existing Rest980 entries remain supported and are listed separately when loaded.

Schedule provisioning is paused when a Roomba+ robot is discovered. Existing helpers and automations are untouched. Refresh the dashboard resource to `/roomba_cleaning/schedule-card.js?v=0.2.1`; do not use the old provisioning card during migration. Provider identity reconciliation and helper adoption remain future work. Roomba+ rooms have no individual select entity IDs or pass options in this inventory.

Verify room and zone names and IDs before migrating schedules. Identity is stable across display-name changes only while provider, map and region IDs remain unchanged.

## v0.2.2 — Smart Map zone inventory

Reads Roomba+ cloud zone selector attributes (options, segment_type, pmap_id, zone_room) from the same device and provider entry as each vacuum. Only options explicitly classified as zone are included; keepout zones are not cleaning targets. No selector state changes, cleaning calls or storage writes are performed. Native room keys from v0.2.1 are unchanged.

Zone names are displayed trimmed but the exact provider option, including trailing spaces, is retained in provider_name. The selector exposes only the current selection's region_id, not a complete name-to-ID mapping. Therefore zone keys are provisional and name-based, and region_id remains null. Renaming a zone may change its provisional key. No provisional key is used for schedule provisioning or dispatch. Duplicate normalized names on the same map are flagged rather than arbitrarily selected.

Inventory adds target_type, identity_status, physical_room_count, zone_count and provisional_identity_count. The existing room_count now counts all discovered cleaning targets. For legacy Rest980, physical room versus zone classification is not available. If no Roomba+ zone selector is exposed, zero zones may be reported; that does not prove no zones exist. Compare against the provider's own zone summary. Provisioning remains paused during Roomba+ migration. Update the card resource to /roomba_cleaning/schedule-card.js?v=0.2.2.

## v0.2.3 — Native zone identities (Classic Smart Maps)

The isolated plus_cache.py adapter reads the already-loaded Roomba+ cloud coordinator map cache, using the provider's own naming resolver and hidden-zone configuration. It reads only the clean-zone list for each map. It does not make a cloud request, change a selector, or run a robot. The cache shape and name resolver are **upstream internals**, not a guaranteed stable API. If unsupported or not ready, discovery still reports provisional zones and a diagnostic status; no IDs are guessed. This adapter is for Classic Smart Maps and does not claim Prime support.

Native zone keys use robot identity, map ID, a zone namespace and native ID. Existing physical-room keys are unchanged. The old name-derived provisional key is retained in provisional_key for reconciliation. Exact provider option names must match unique cache records. Duplicate native IDs on the same map are rejected; room and zone IDs may legitimately share a number. Existing schedule helpers and automations are not changed. Provisioning remains paused.

New inventory fields: native_zone_count, per-robot zone_identity_source_status, and per-zone identity_source and provisional_key (when resolved). Update the optional card URL to /roomba_cleaning/schedule-card.js?v=0.2.3.


## v0.2.4 — Explicit migration mapping

An authenticated administrator can preview a batch of mappings using Developer Tools > Actions.
Use the original Rest980 inventory (full selector identity and entity ID) and current
Roomba+ inventory (full target identity). Do not match by names alone: inspect the robot,
map, target type and region before confirming. The action requires every submitted target
to be currently available with a unique native identity.

```yaml
action: roomba_cleaning.map_legacy_targets
data:
  confirm: false
  mappings:
    - legacy_key: "<64-character legacy selector identity>"
      legacy_entity_id: select.original_room_selector
      target_key: "<64-character current native target identity>"
```

Preview is read-only. Review the returned robot, target and helper candidates. Repeat with
`confirm: true` only after checking each association. Confirmed mappings persist in the
integration config entry; identical re-submission is safe, conflicting reassignments are
rejected. No private storage files are edited. Correction/removal UI is not implemented
in this preview. Existing helper storage IDs are recognized through both the legacy and
native identity markers, with multiple candidates reported as a conflict. A missing helper
remains missing; no helper is created. Stored mappings for absent targets are reported
rather than removed. The registry-level helper association is advisory, not a verification
of native schedule contents. Schedule provisioning remains paused even if Roomba+ is
temporarily unavailable after mapping.

The inventory exposes migration_mapping_count, migration_mapped_count and
migration_orphaned_keys, plus per-target legacy_key, legacy_entity_id, native_schedule_marker
and schedule_status (migration_linked, migration_missing, conflict or migration_pending).
The optional card URL is /roomba_cleaning/schedule-card.js?v=0.2.4.
No schedules are imported, enabled, changed or deleted; no cleaning commands run.
