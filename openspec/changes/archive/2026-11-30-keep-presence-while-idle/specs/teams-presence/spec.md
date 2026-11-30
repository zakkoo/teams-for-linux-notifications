# Spec Delta

## Purpose

Keeps the presence the user set in Teams for Linux unchanged while they are away from the keyboard, by telling Teams the machine is still in use, and removes every trace of that when the user turns it off.

## ADDED Requirements

### Requirement: Presence is kept while the user is idle
While the `keepPresence` setting is on, the plugin SHALL make Teams for Linux treat the system as in use, so that a period without keyboard or mouse input does not change the user's presence. The plugin SHALL NOT choose or write a presence itself: whatever the user set (Available, Busy, Do not disturb, Be right back, Away) SHALL stay as set. While the setting is off, the plugin SHALL NOT influence presence in any way.

#### Scenario: Available stays Available
- **WHEN** the setting is on, Teams for Linux has been restarted once since it was turned on, and the user leaves the unlocked machine untouched for more than five minutes
- **THEN** their presence is still Available

#### Scenario: A manual status survives
- **WHEN** the setting is on and the user sets Busy, then leaves the machine untouched for more than five minutes
- **THEN** their presence is still Busy

#### Scenario: Setting off
- **WHEN** the setting is off, Teams for Linux has been restarted since it was turned off, and the user leaves the machine untouched for more than five minutes
- **THEN** Teams shows Appear away as it does without the plugin

### Requirement: Turning it on edits only the idle state keys
Turning the setting on SHALL set `idleDetection.forceState` to true and `idleDetection.stateFile` to `teams-for-linux-idle-state` inside the user's runtime directory (`$XDG_RUNTIME_DIR`) in the Teams for Linux user config, and SHALL leave every other key as it was. It SHALL NOT set `setAwayOnIdle`. A rewrite SHALL keep a timestamped backup, as for Connect. When both keys already hold these values the file SHALL NOT be rewritten.

#### Scenario: Existing config
- **WHEN** the Teams config holds the Connect keys and unrelated keys, and the user turns the setting on
- **THEN** `idleDetection.forceState` is true, `idleDetection.stateFile` names the file in the runtime directory, every other key is unchanged, and a timestamped backup of the previous file exists

#### Scenario: Already set
- **WHEN** both keys are already in place and the setting is turned on again or the plugin loads with the setting on
- **THEN** the config file is not rewritten and no new backup appears

#### Scenario: Unreadable config
- **WHEN** the Teams config is not valid JSON and the user turns the setting on
- **THEN** the file is left as it is and the popup says the Teams for Linux config could not be edited

#### Scenario: No runtime directory
- **WHEN** `XDG_RUNTIME_DIR` is not set and the user turns the setting on
- **THEN** the Teams config is left as it is and the popup says the Teams for Linux config could not be edited

### Requirement: A state file the user configured is kept
When the Teams config already names an `idleDetection.stateFile` that is not the plugin's, the plugin SHALL leave that key as it is, SHALL use that file (with `$USER` expanded as Teams for Linux expands it) as the idle state file, and SHALL NOT remove the key when the setting is turned off.

#### Scenario: Own state file survives a round trip
- **WHEN** the Teams config holds `idleDetection.stateFile` set to `/home/me/.cache/teams-idle`, and the user turns the setting on and then off
- **THEN** `idleDetection.stateFile` is still `/home/me/.cache/teams-idle`, and while the setting was on that file contained `active`

### Requirement: Restart hint when the config changed
When turning the setting on or off rewrote the Teams config, the popup SHALL tell the user to restart Teams for Linux once. When nothing was rewritten it SHALL NOT ask for a restart.

#### Scenario: First time on
- **WHEN** the user turns the setting on and the keys were not in the Teams config before
- **THEN** the popup says to restart Teams for Linux once

#### Scenario: Plugin loads with the setting already applied
- **WHEN** the shell starts with the setting on and the keys already in the Teams config
- **THEN** no restart hint is shown

### Requirement: The idle state file says active while the setting is on
While the setting is on and the plugin is loaded, the idle state file SHALL contain the single word `active`. The plugin SHALL write it when the setting turns on and when the plugin loads, and SHALL restore it within ten seconds whenever it is missing or holds anything else. The plugin SHALL NOT write any other content to it.

#### Scenario: Teams quits and starts again
- **WHEN** the setting is on and Teams for Linux deletes the state file as it quits
- **THEN** within ten seconds the file exists again and contains `active`

#### Scenario: Something else changed the file
- **WHEN** the setting is on and the file is overwritten with `inactive`
- **THEN** within ten seconds it contains `active` again

#### Scenario: Shell starts
- **WHEN** the shell loads the plugin with the setting on and no state file exists
- **THEN** within ten seconds the file exists and contains `active`

### Requirement: The idle state file is written safely
The plugin SHALL NOT place the idle state file in a directory shared between accounts. It SHALL create the file readable and writable by the user only, and SHALL NOT write through a symbolic link at that path.

#### Scenario: Not in the shared temp directory
- **WHEN** the user turns the setting on with no `idleDetection.stateFile` configured
- **THEN** no file named `teams-for-linux-idle-state-*` is created in `/tmp`

#### Scenario: New file is private
- **WHEN** the plugin creates the state file
- **THEN** its mode is 0600

#### Scenario: Symbolic link at the path
- **WHEN** the state file path is a symbolic link to another file
- **THEN** that other file is not modified

### Requirement: Turning it off removes only what the feature added
Turning the setting off SHALL stop the plugin from writing the state file, SHALL remove `idleDetection.forceState` and the plugin's own `idleDetection.stateFile` from the Teams config (dropping `idleDetection` only when nothing else is left in it) with a backup, SHALL leave every other key unchanged, and SHALL delete the state file only if it contains `active`.

#### Scenario: Round trip
- **WHEN** the Teams config holds the Connect keys and unrelated keys, and the user turns the setting on and then off
- **THEN** the config is equal to what it was before the setting was turned on

#### Scenario: User's own idle keys stay
- **WHEN** the Teams config holds `idleDetection.timeout` set by the user, and the user turns the setting on and then off
- **THEN** `idleDetection.timeout` is still there with its value, and `idleDetection.forceState` and `idleDetection.stateFile` are gone

#### Scenario: State file removed
- **WHEN** the user turns the setting off and the state file contains `active`
- **THEN** the file no longer exists and is not created again

#### Scenario: Foreign content kept
- **WHEN** the user turns the setting off and the state file contains `inactive`
- **THEN** the file is left as it is

### Requirement: Quit and unload leave the Teams config alone
When the plugin unloads (Quit plugin, plugin disabled, shell exit) it SHALL stop writing the state file and SHALL NOT edit the Teams config or delete the state file. Connect and Disconnect SHALL NOT add, change or remove `idleDetection`.

#### Scenario: Quit plugin with the setting on
- **WHEN** the setting is on and the user confirms "Quit plugin"
- **THEN** the Teams config still holds the two keys, and after Teams for Linux next exits the state file is gone and is not created again

#### Scenario: Disconnect with the setting on
- **WHEN** the setting is on and the user activates "Disconnect Teams for Linux"
- **THEN** `idleDetection.forceState` is still true and the state file still contains `active`
