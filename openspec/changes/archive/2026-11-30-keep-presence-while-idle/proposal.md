# Proposal

## Why

Since Teams for Linux 2.32.1 (Electron 45) the app receives Hyprland's idle signal. After five minutes without keyboard or mouse input it calls Teams' own idle transition, and the user's presence becomes Appear away, even with "set away on idle" left off. Before that release a status the user set stayed as set. Teams for Linux has a switch that restores this (`idleDetection.forceState` plus a state file), but Teams deletes the file every time it quits, so something has to keep writing it. This plugin already edits the Teams config and already runs next to Teams.

## What Changes

- New setting `keepPresence`, off by default, in the manifest and in the popup settings.
- While it is on, the plugin adds two keys to the Teams for Linux config (backup kept, every other key untouched): `idleDetection.forceState: true`, and `idleDetection.stateFile` pointing at a file in the user's private runtime directory (`$XDG_RUNTIME_DIR/teams-for-linux-idle-state`). It keeps that file holding the single word `active`, rewriting it within a few seconds whenever it is missing or holds anything else.
- The state file is deliberately not Teams' default `/tmp/teams-for-linux-idle-state-$USER`. `/tmp` is shared between accounts and the name is predictable; the runtime directory is readable and writable by the user only. A `stateFile` the user already configured is kept and used.
- When the config was rewritten, the popup tells the user to restart Teams for Linux once. Later file updates need no restart.
- Turning the setting off removes the keys the plugin added and removes the state file if it still says `active`.
- Quit plugin stays as it is: it leaves the Teams config alone. Once Teams next exits it deletes the file, nobody rewrites it, and the real idle signal applies again.
- Not changed: the MQTT broker and its Connect / Disconnect keys, calendar, reminders, Omarchy's idle handling, screensaver and lock. The plugin never writes a presence through D-Bus or MQTT, never writes `inactive`, never sets `setAwayOnIdle`, and runs no idle watcher of its own.

## Capabilities

### New Capabilities
- `teams-presence`: keeping the user's Teams presence unchanged while they are away from the keyboard, and undoing that cleanly.

### Modified Capabilities
- `plugin-settings`: "Settings declared in the manifest" gains `keepPresence` (false).

## Impact

- `scripts/teams-config.py`: three new actions (add the keys, remove the keys and the file, hold the file). Connect / Disconnect / status and the exact MQTT blob they manage are unchanged.
- `Service.qml`: one more child process while the setting is on, and the config edit when the setting changes.
- `BarWidget.qml`, `ServiceRegistry.qml`, `manifest.json`, `Panel.qml`: the new setting and its toggle.
- `tests/test_teams_config.py`, `tests/test_plugin_structure.py`, `README.md`, `CHANGELOG.md`, version 0.3.18.
- User files touched at run time: the Teams for Linux `config.json` and `$XDG_RUNTIME_DIR/teams-for-linux-idle-state`.
- No new dependency. Works with the native Teams for Linux package; Flatpak and Snap sandboxes do not see the state file.
