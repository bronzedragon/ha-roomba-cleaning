# Changelog

## 0.6.2
- Add explicitly armed, persistent automatic native schedule dispatch, off by default.
- Evaluate near-real-time starts every five seconds and native schedule transitions; skip missed starts, DST repeats, and stale starts.
- Reserve each wall-clock slot before any provider submission; independently submit commissioned uniform-pass room groups on each robot.
- Share manual/automatic dispatch lock and persistent per-robot cooldown; recheck legacy, active helper, battery, dock, permissions, and expiry before submission.
- Expose bounded persistent execution history and skipped group reasons. Do not retry failed or uncertain submissions.
- Zones and mixed-pass groups remain preview-only.

## 0.6.1
- Add an administrator-only acknowledgement for permanently deleted legacy automation IDs, scoped to the exact staged import plan.
- Match registry-only entries as well as runtime states; unavailable, ambiguous, running and enabled entries still block commissioning.
- Reject acknowledgement before Home Assistant and its automation runtime are ready.
- Preserve schedules and controls; automatic execution remains disabled.

## 0.6.0
- Add explicit administrator-only one-time room-group commissioning using the existing dry-run planner.
- Verify all imported legacy automation IDs are uniquely resolved, off and not running before submitting.
- Require master permission, an exact reference schedule, robot, expected room names and shared pass count, and an explicit START CLEANING NOW confirmation.
- Persist attempt records before calling Roomba+, enforce a five-minute per-robot cooldown, and never automatically retry.
- Automatic scheduling, zones and mixed-pass commissioning remain disabled pending physical validation.

## 0.5.0
- Add administrator-only dry-run preview for explicit schedule starts using freshly synchronized helpers.
- Group simultaneous same-robot, same-map room routines into one illustrative Roomba+ action; preserve pass policy.
- Resolve battery readings from provider device entities, report conflicts, and explain permission and readiness blockers.
- Refuse ambiguous maps, names, zone IDs and unsafe mixed action groups. No cleaning commands, automatic scheduling, or legacy automation edits.

## 0.4.0
- Add persistent global, robot and native-target scheduling permission switches.
- Read native schedule contents and detect changes to imported blocks without rewriting helpers.
- Add target pass and battery-threshold overrides, weekly schedule previews and next-start diagnostics.
- Group the management card by robot and collapse provisioning/import tools into maintenance.
- Flag new native targets pending reconciliation; retain unavailable controls and orphaned helpers.
- Keep all cleaning execution disabled.

## 0.3.1
- Register the bundled card in the Lovelace Add card picker.
- Supply the default inventory sensor configuration and avoid duplicate picker entries.
- Preserve staged import plans, schedules and automation configuration.

## 0.3.0
- Add strict administrator-only preview and staging of exported Rest980 scheduled automations.
- Preserve trigger weekdays, start time, pass count, battery threshold and source automation ID.
- Import one-minute native schedule blocks into verified empty helpers through the dashboard card.
- Reject conflicting or nonempty helpers and skip exact matches on retry.
- Existing automations remain unchanged; cleaning execution remains disabled.

## 0.2.5
- Open the provisioning gate only for a complete, available and conflict-free migrated inventory.
- Create empty native helpers after explicit administrator confirmation; recognize both legacy and native markers.
- Detect orphaned marked helpers without removing them.
- Attempt automatic Lovelace resource registration and version updates, with manual fallback.
- Keep robot cleaning execution disabled and leave existing schedules and automations unchanged.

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

