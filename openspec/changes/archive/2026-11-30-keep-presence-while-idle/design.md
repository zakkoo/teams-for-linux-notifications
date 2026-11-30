# Design

## Context

See proposal.md for the motivation. What the installed Teams for Linux (2.32.1, `/opt/teams-for-linux/resources/app.asar`) does, read from its idle monitor source:

- `idleDetection.forceState` and `idleDetection.stateFile` are read from the config held in memory, so a change needs a Teams restart.
- With `forceState` on, each idle check reads the state file, trims it, and takes `active` or `inactive` as the system state. A missing file or any other content falls through to the compositor's idle signal.
- The path is `idleDetection.stateFile`, default `/tmp/teams-for-linux-idle-state-$USER`. The only expansion is `$USER`, replaced by `process.env.USER || process.env.USERNAME || 'unknown'`.
- On process exit, with `forceState` on, Teams deletes the file.

In this repo, `scripts/teams-config.py` owns every edit of the Teams config: `load`, `save` (timestamped backup, file mode kept), `_merge`, `_strip`, `_matches`. `managed(port, prefix)` is the exact blob Connect / Disconnect / status work on, and `tests/test_teams_config.py` asserts that blob key for key. `Service.qml` is the one shell-owned object: it runs the bridge as a child process, restarts it after `bridgeRestartDelayMs`, and has an `unloading` flag for teardown. Settings reach it from `BarWidget.qml`, which pushes every value from shell.json.

The marketplace's review guidance (`SECURITY.md` in `omacom/omarchy-plugin-marketplace`) says runtime state belongs in an owner-only directory such as `$XDG_RUNTIME_DIR`, not in shared `/tmp`, and its submission checklist requires that a plugin does not overwrite user configuration without explicit consent.

## Goals / Non-Goals

**Goals:**
- One switch that restores the pre-2.32.1 behaviour and undoes itself completely.
- No state in a directory other accounts can write to.
- Reuse the config helper's merge, strip and backup code as it is.

**Non-Goals:**
- Detecting whether the user is really idle, or writing `inactive`.
- Setting a presence through D-Bus `SetStatus` or MQTT.
- Touching Omarchy's idle handling, the screensaver or the lock.
- Supporting Flatpak or Snap installs of Teams for Linux (see Risks).
- Remembering whether `forceState` was already in the config before the setting was turned on (see Risks).

## Decisions

**1. The state file lives in `$XDG_RUNTIME_DIR`, and the plugin writes `stateFile` to say so.**
Path: `$XDG_RUNTIME_DIR/teams-for-linux-idle-state`, written into the config as a literal absolute path because Teams expands nothing but `$USER`. The runtime directory is mode 0700 and owned by the user, so no other account can plant a file or a link there, and it is cleared at logout.

Alternative: Teams' default in `/tmp`, which needs only one config key. Rejected: the name is predictable in a shared directory, so another account can create the file first (the sticky bit then stops the user from replacing it) and decide what Teams sees; it is also the pattern the marketplace guidance tells authors to move away from. One extra key that the plugin adds and removes itself is the smaller cost.

If `XDG_RUNTIME_DIR` is not set the actions fail with a message and a non-zero exit, and nothing is written. A Wayland session always has it.

**2. The keys the feature owns are computed from the config.**
`presence(cfg)` returns `{"idleDetection": {"forceState": True, "stateFile": <ours>}}`, leaving `stateFile` out when the config already holds a different string there. That one function is what `_matches`, `_merge` and `_strip` are called with, so a state file the user configured is never overwritten on the way in and never removed on the way out. `state_file(cfg)` returns the configured `stateFile` with `$USER` expanded the way Teams does it, or ours when none is configured. It gives the same answer before and after `presence-on`, so it does not matter which of the two child processes reads the config first.

`presence(cfg)` is never part of `managed()`, so Connect, Disconnect, status and their tests are untouched.

**3. Three new actions in `teams-config.py`.**
- `presence-on`: if `_matches(cfg, presence(cfg))` do nothing and print `unchanged`; otherwise `_merge`, `save`, print `changed`.
- `presence-off`: resolve the state file, then the same with `_strip`; then delete the state file if its trimmed content is `active`.
- `presence-hold`: resolve the state file once, then loop forever; every 5 seconds, if the file's trimmed content is not `active`, write `active`.

`changed` / `unchanged` on stdout is how the popup knows whether a restart is needed, and skipping the save when nothing changes avoids a new backup on every shell start. `presence-hold` takes `--interval` so the tests do not wait 5 seconds; tests choose the location through `XDG_RUNTIME_DIR` and `--config`.

Alternative: a separate script for the loop. Rejected because the state file path and the config loader would then live in two files; `teams-config.py` cannot be imported by name (hyphen).

**4. The file is written without following links and owner-only.**
`os.open(path, O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0o600)`. In the runtime directory this is belt and braces; it matters when the user configured their own `stateFile` somewhere else. A failed write is logged to stderr and retried on the next tick; the loop does not exit.

**5. A dedicated child process holds the file, not the bridge and not a QML timer.**
`Service.qml` gets one more `Process` running `teams-config.py presence-hold` while `keepPresence` is on, restarted after `bridgeRestartDelayMs` if it exits while the setting is still on.
- Not a `--keep-active` flag on the bridge: changing the bridge's command restarts it, which would drop the Teams MQTT connection on every toggle, and a bridge that cannot bind its port would also stop presence from being kept.
- Not a QML `Timer` spawning Python every few seconds, and not Quickshell's `FileView`: the first forks constantly, the second gives no control over link following or file mode.

**6. The service reacts to the setting, not the popup.**
`BarWidget.qml` pushes `svc.keepPresence`. `Service.qml` runs `presence-on` when it becomes true and `presence-off` when it becomes false, so the shell's own settings form works too. The property starts false, so a load with the setting off runs nothing, and a load with the setting on runs `presence-on` once, which prints `unchanged` on every start after the first.

`presence-off` is started only after the hold process has exited (from its `onExited`, or at once if it was not running), so the loop cannot write `active` back after the file was removed. During teardown (`unloading`) neither `presence-off` nor a restart of the hold process runs; that is what keeps Quit plugin from touching the Teams config.

**7. The hint lives on the service, and the toggle states what it edits.**
`Service.qml` exposes `presenceHint`: "Restart Teams for Linux once to apply." after `changed`, empty after `unchanged`, "Could not edit the Teams for Linux config (see shell log)" on a non-zero exit. `Panel.qml` shows it under the new toggle, which uses the existing `Toggle` component next to "Reminder card as well". The toggle's description says that turning it on edits the Teams for Linux config and keeps a backup; with the setting off by default, that is the explicit consent the submission checklist asks for.

## Risks / Trade-offs

- [The config now holds a path with the user's numeric id, `/run/user/<uid>/…`] → harmless on one machine; a config copied to an account with a different uid points at a directory that account cannot use, and presence falls back to the real idle signal until the setting is toggled off and on there.
- [The user already had `forceState: true` for a script of their own] → turning the setting off removes it. Disconnect has the same rule for its keys. The backup holds the previous file. Their own `stateFile` is kept (decision 2).
- [Teams for Linux from Flatpak or Snap] → the sandbox sees neither the host's `/tmp` nor its runtime directory, so the setting has no effect there. The keys are still added and removed cleanly. The README and the toggle's description say the setting is for the native package.
- [Teams starts and runs its first idle check before the 5-second tick restored the file] → that one check uses the real idle signal; the next check, 10 seconds later, reads `active`. Presence only flips after 5 minutes idle, so nothing is visible.
- [Setting on, Teams not restarted yet] → nothing changes until the restart. The popup hint covers it.
- [Setting on, then Quit plugin] → the keys stay in the Teams config. With no file after the next Teams exit, Teams uses the real idle signal, so the leftover keys have no effect.
- [The user never goes Away automatically while the setting is on, including overnight on an unlocked machine] → this is the requested behaviour; the toggle's description says so.
- [Marketplace automated baseline] → it flags installers, package managers, privilege tools, unit management, bundled binaries, remote code and privileged process control driven from shared temp files. This change adds none of them: one more `python3` child of the shell, no network, no privilege, nothing secret on a command line, no file in `/tmp`.
