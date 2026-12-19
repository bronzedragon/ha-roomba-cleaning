# Roomba Cleaning Manager

Schedule management and guarded room-cleaning commissioning for [Roomba+](https://github.com/johnnyh1975/ha_roomba_plus), with legacy Rest980 migration.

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

## v0.2.5 — Provisioning after verified identity migration

The inventory opens the helper provisioning gate only when the complete current robot
inventory is available, all Roomba+ targets have confirmed native mappings, and no
unresolved identities, conflicting helpers, mixed providers or orphaned mappings remain.
Legacy-only installations remain supported. Newly discovered unmapped targets close
the gate until reconciled; a native-only onboarding flow is a later milestone.
The schedule card still requires administrator confirmation and a fresh native
schedule/list check before each create. New empty schedules use the native identity
marker and robot-qualified display names. Existing legacy and native helper markers
are recognized; existing helpers are never changed. Unmarked manual helpers are not
automatically adopted: review them before creating missing schedules. Use one browser
session at a time; native collection create is not an atomic compare-and-create API.

When Lovelace uses its storage-managed resource collection, the integration attempts to
register the bundled schedule-card.js module automatically or update a single existing
matching relative URL to the installed version. Existing unrelated resources are left
alone. No direct .storage file edits occur. Duplicate or incompatible matching resource
entries are reported rather than silently deleted. This uses an isolated HA internal
collection adapter; unsupported versions and YAML resource mode require manual fallback.
Resource registration is attempted at integration setup and is not removed on unload,
so dashboard references are not silently broken. In YAML mode set the resource yourself:
```yaml
lovelace:
  resource_mode: yaml
  resources:
    - url: /roomba_cleaning/schedule-card.js?v=0.2.5
      type: module
```

For storage mode, use Settings > Dashboards > Resources if the automatic registration
status indicates a fallback. Add the card manually:
```yaml
type: custom:roomba-cleaning-schedule-card
entity: sensor.roomba_cleaning_manager_inventory
```
Refresh the card, review existing helpers, then choose Create missing schedules.
The inventory should eventually report all intended helpers linked. Schedule content,
battery conditions, pass counts, automation imports and robot execution are unchanged.

New diagnostics: schedule_provisioning_reason, schedule_orphan_candidates,
cleaning_execution_enabled (always false), resource_registration_status and per-target
creation_marker. Existing schedule associations are advisory until verified through
the native collection by the card.

## v0.3.0 — Legacy automation import

This version imports a narrowly supported legacy Rest980 automation format supplied
as an exported YAML list, not arbitrary executable automation code, and does not
scan or modify the live automation files. Use Developer Tools > Actions:

```yaml
action: roomba_cleaning.import_legacy_automations
data:
  confirm: false
  legacy_robots:
    vacuum.new_robot:
      vacuum_entity_id: vacuum.old_robot
      device_id: old_device_registry_id
      battery_entity_id: sensor.old_battery
      battery_registry_id: old_battery_registry_id
  automations:
    - id: "example"
      alias: Clean Kitchen
      mode: single
      triggers:
        - trigger: time
          at: "09:00:00"
          weekday: [mon, fri]
      conditions:
        - condition: numeric_state
          entity_id: sensor.old_battery
          above: 90
      actions:
        - action: select.select_option
          target:
            entity_id: select.old_kitchen
          data:
            option: Two Passes
        - action: vacuum.start
          target:
            entity_id: vacuum.old_robot
        - action: select.select_option
          target:
            entity_id: select.old_kitchen
          data:
            option: Don't Clean
```

Explicit legacy robot bindings protect against assigning a routine to the wrong
vacuum. The importer validates one weekly time trigger, a single numeric-state
battery threshold or equivalent battery device condition, and the exact
select/start/reset sequence. It rejects unknown selectors, ambiguous or disabled
helpers, unsupported steps, adjacent/overlapping blocks and midnight-crossing
or sub-minute triggers, rather than attempting a partial import. Original automation
IDs must be strings. The target identity is the existing verified mapping.

Preview (`confirm: false`) generates a deterministic plan without saving or
updating any helper. Verify each target, start time, weekday, pass count and
threshold. Repeat with `confirm: true` to stage the plan in the integration
configuration; staging does not update any native schedule. A different staged
plan is not silently replaced (plan replacement is not implemented yet).

In the schedule card, Refresh displays the staged plan and verifies each native
helper against the registry. Click Import staged routines and confirm to apply.
Only empty helpers can be updated; exact matches are skipped, and conflicting,
nonempty or disabled helpers block the batch. Each update is preceded by a
fresh schedule/list check. The card uses the native schedule/update API, preserving
helper IDs, name and icon. Import uses one-minute blocks beginning at the original
trigger time, with scalar block metadata (rcm_passes, rcm_battery_above,
rcm_source_id). The one-minute duration is a trigger window, not a cleaning duration.

Native schedule updates are not transactional; if an error occurs mid-batch,
review the status and retry after refreshing. Use a single administrator browser
session and avoid editing the helpers concurrently. An exact previously imported
block set is safe to retry; manual modifications are not overwritten.

The source automations remain untouched, and cleaning execution is still disabled
in this integration. Existing independent automations may still run as configured.
No cleaning service is called by import. The optional manual resource fallback
URL is /roomba_cleaning/schedule-card.js?v=0.3.0.

## v0.3.1 — Card picker registration

After restart and a full frontend reload, choose **Edit dashboard > Add card** and
search for **Roomba Cleaning Manager**. The card supplies the default inventory
sensor automatically. Existing manually configured cards are unchanged. The
integration registers the resource automatically where supported; if necessary,
manually use /roomba_cleaning/schedule-card.js?v=0.3.1 as a JavaScript module.
The manual card configuration documented above remains supported. This update
does not change or clear an existing staged import plan.

## v0.4.0 — Schedule management and synchronization

The integration reads current native schedule contents through
`schedule.get_schedule` at each inventory refresh (normally every 30 seconds).
The weekly helper schedule remains the source of truth. Native edits are reflected
in the manager; an edited imported schedule is flagged rather than restored.
Only RCM block metadata is copied into diagnostics; unrelated native data remains
untouched. Unavailable, malformed or ambiguous responses do not authorize cleaning.

The integration creates native switch entities for the master, each discovered
Roomba+ robot and each native target. Their identities are stable within the manager
config entry. Master scheduling permission defaults OFF; robot and target permissions
default ON. The master and individual switches are only scheduling permissions —
**this build does not execute any cleaning, even when all switches are on.**
Newly discovered native targets receive a control but remain flagged as mapping
pending until explicitly reconciled; absent targets' controls are retained and
unavailable. Existing helper IDs and names are not rewritten after target renames.

Each target may override passes (1 or 2) and exclusive battery threshold (0–99).
An explicit target override wins over native block metadata; otherwise the block's
`rcm_passes` and `rcm_battery_above` are used, falling back to 2 passes and >90%.
Clearing overrides restores the block/default policy. These are policy previews
only; no robot commands are implemented. The card shows weekly blocks grouped by
robot with expandable settings per room, and retains the old provisioning/import
workflow under Schedule maintenance and migration.

Example admin action (replace the key with an actual inventory target identity):
```yaml
action: roomba_cleaning.set_schedule_controls
data:
  scope: target
  key: "<native target key>"
  enabled: true
  passes: 2
  battery_above: 90
```
To clear use `passes: null` or `battery_above: null` in YAML. The global scope
omits the key; robot and target scopes use their stable inventory keys. Changes
persist in the manager config entry without editing schedules or automations.

Diagnostics: schedule_master_enabled, schedule_synced_count,
schedule_configured_count, schedule_weekly_block_count, schedule_invalid_count,
schedule_unsynced_count, schedule_sync_status, schedule_new_native_targets,
schedule_next_enabled_start, and per-target schedule_week, schedule_enabled,
schedule_effective_enabled, schedule_next_start, schedule_import_baseline and
policy overrides. Next-start calculations are a local-time preview (first
occurrence at repeated DST times, nonexistent times skipped). No scheduling
events are dispatched. The legacy routines retain their existing independent
behavior; disable them only after the execution milestone is validated.

Resource fallback: /roomba_cleaning/schedule-card.js?v=0.5.0.

## Dry-run execution preview (0.5.0)

In Developer Tools → Actions, run:

```yaml
action: roomba_cleaning.preview_cleaning
data:
  at: "2026-12-19T19:00:00-05:00"
```

The response shows due targets, skipped disabled targets, proposed provider actions
and blockers. The timestamp is converted to Home Assistant's local timezone and
matches block starts exactly, not the entire active interval. Battery and vacuum
state are observed now, not predicted for the simulated start. Master OFF remains
a reported blocker; keep it OFF for initial acceptance. A preview is never a
request to execute, even when all conditions pass.

Same-robot room starts on the same map are combined. Distinct pass counts use
Roomba+'s per-room pass field. Zone-only groups use native zone IDs and a shared
pass setting. Mixed room/zone groups, multiple maps, ambiguous identities, mixed
zone passes and incomplete synchronization are blocked rather than issuing multiple
commands. The action contract was inspected against the upstream Roomba+ source;
installed service-schema compatibility and physical behavior still require live
validation before dispatch can be implemented. Readings must agree when both a
vacuum battery attribute and provider battery sensors report values. Battery must
be strictly above the configured threshold; the robot must be docked. No commands,
automatic execution, native helper writes or legacy automation edits occur.


## Live room-group commissioning (0.6.0)

Automatic schedule execution is still OFF. The administrator-only
`roomba_cleaning.commission_cleaning` action submits one real room group on
one robot **immediately**, not at the supplied reference schedule start. Use
a previous dry-run result, temporarily enable the manager master, verify all
legacy automations are disabled, and supervise the robot. Example:

```yaml
action: roomba_cleaning.commission_cleaning
data:
  reference_start: "2026-12-19T19:00:00-05:00"
  robot_entity_id: vacuum.storage_room_downstairs_rosie_2
  expected_rooms:
    - Office
  expected_passes: 2
  confirmation: START CLEANING NOW
```

The action recomputes the requested group, checks permissions, exact room
names, shared pass count, docked status, current battery above every
threshold, current inventory/schedule integrity, and imported legacy
automation states by ID. Missing/ambiguous automation IDs, enabled or
running automations, disabled controls, unknown battery, unknown helpers,
and any schedule mismatch block submission. The inventory diagnostic
attribute `legacy_automation_gate` shows verification results. In 0.6.0, deleted
legacy automations were not treated as proven disabled. See the 0.6.1 acknowledgement workflow below.
One attempt is persisted per robot prior to provider submission, with a
five-minute cooldown; failed or unknown outcomes are not automatically
retried. A completed provider service call is not proof of mission success.
Use physical observation, and return the robot to its dock before the
next test. Zones and mixed-pass room groups remain preview-only.
Disable the manager master after the test. In v0.6.0–0.6.1 no automatic triggers were installed; v0.6.2 introduces the
separate arming workflow described below. Never re-enable legacy routines
while automatic dispatch is armed.

Resource fallback: /roomba_cleaning/schedule-card.js?v=0.6.1.

### Deleted legacy automation acknowledgement (0.6.1)

If you permanently removed the imported automations instead of switching them
off, inspect the inventory's `legacy_automation_gate` attribute. If the rows
show `missing` (or `disabled` for retained automations), use the read-only
migration acknowledgement action:

```yaml
action: roomba_cleaning.acknowledge_legacy_removal
data:
  plan_id: "<exact plan_id from legacy_automation_gate>"
  confirmation: LEGACY AUTOMATIONS DELETED
```

This action stores the admin's explicit confirmation of the IDs absent from
both the Home Assistant state machine and entity registry. It does not delete,
disable or run anything; it never bypasses a live or registry-only entry.
Unavailable, ambiguous, enabled or running automations, incomplete runtime
startup, and changed import plans are not accepted. A reappearing automation
is evaluated by its actual current state and never by the saved acknowledgement.
A successful acknowledgement survives restarts and results in
`removed_acknowledged` for each still-absent approved ID. It does not enable
automatic scheduling. Continue the 0.6.0 commissioning workflow after verifying
that `legacy_automation_gate.ready` is true.

## Automatic native schedule execution (0.6.2)

Automatic dispatch is **disarmed by default**, including when upgrading with
master permission previously enabled. After live commissioning and verifying
the legacy migration gate, explicitly arm it:

```yaml
action: roomba_cleaning.set_automatic_execution
data:
  enabled: true
  confirmation: ENABLE AUTOMATIC CLEANING
```

Master permission must be enabled before arming; all native room/zone helpers
must be synchronized and the legacy gate must be ready. Both the master
permission and robot/target permissions remain independent scheduling gates.
The arm state persists across restart. Disarm (without confirmation) using:

```yaml
action: roomba_cleaning.set_automatic_execution
data:
  enabled: false
```

Disarming prevents new submissions but does not interrupt a robot already
cleaning. Manual commissioning requires disarming first. The scheduler reads
native weekly helper starts on a five-second timer, with active native
schedule events prompting a fresh read. Starts must be within 30 seconds of
observation and 45 seconds of submission, and the linked helpers must be on.
It groups same-start known rooms of the same map and shared pass count, using
the physically commissioned Roomba+ room action. Different robots may receive
one separate request each. Mixed room/zone, zone-only, and mixed-pass groups
are skipped until their live contracts have been verified. Low or unknown
battery, unsynchronized helpers, disabled master/robot/room, unavailable or
not-docked robots, expired starts, legacy conflicts, and recent attempts block
execution. No missed starts are replayed on startup or arming or after
permission edits; skipped/failed starts are not retried. Short-window evaluation
can miss a start during an outage, prolonged provider read or busy dispatcher.

A persistent slot reservation precedes any command; local wall time slots
are consumed once and the second occurrence in a repeated DST hour is skipped.
Manual and automatic submissions share a per-robot five-minute cooldown and
a dispatch lock. History retains the latest 256 slots (latest 20 shown in the
inventory). A completed provider call is not physical proof of mission success.
If a command times out or the system shuts down after reservation, assume an
unknown outcome, inspect the robot, and do not retry automatically.

Inventory diagnostics: `automatic_execution_armed`, `cleaning_execution_enabled`,
`scheduler_storage_ok`, `scheduler_last_error`, `scheduler_history_count`,
and `scheduler_recent_history`. No native schedules or automations are changed.
Resource fallback: /roomba_cleaning/schedule-card.js?v=0.6.2.
