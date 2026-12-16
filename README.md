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
