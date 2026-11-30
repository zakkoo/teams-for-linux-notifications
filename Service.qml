import QtQuick
import Quickshell
import Quickshell.Io
import "." as Plugin
import "Model.js" as Model

// Mounted once per shell. The bar builds one widget per monitor; the bridge,
// its state, the toast bookkeeping and the dismissals must not be per screen.
Item {
  id: root
  width: 0
  height: 0
  visible: false

  property var shell: null
  property var manifest: null
  property var pluginRegistry: null
  property var barWidgetRegistry: null
  property string omarchyPath: ""

  // Pushed by the widget from its shell.json settings.
  readonly property var defaults: Plugin.ServiceRegistry.defaults
  property int horizonMinutes: defaults.horizonMinutes
  property int leadMinutes: defaults.leadMinutes
  property bool toast: defaults.toast
  property int pollMinutes: defaults.pollMinutes
  property int mqttPort: defaults.mqttPort
  property string mqttPrefix: defaults.mqttPrefix
  property bool keepPresence: defaults.keepPresence

  // The bar, cards and countdowns re-evaluate on this tick (the spec's "within 15 seconds").
  readonly property int tickMs: 15000
  // A crashed bridge comes back after this (the spec's "short delay").
  readonly property int bridgeRestartDelayMs: 3000

  // Bridge state, one JSON line per change on stdout.
  property bool connected: false
  property bool inCall: false
  property bool meetingStarted: false
  property real pulseAt: 0
  property string bridgeError: ""
  property var events: []
  property bool bridgeAlive: false
  property bool teamsWired: true   // teams-config.py status
  property string presenceHint: ""  // shown under the keep-my-status toggle

  property real nowMs: Date.now()
  // Per event id: skipped for good (middle-click, dismiss once started, left its call).
  property var dismissed: ({})
  // Per event id: show the reminder card no earlier than this (ms). A snooze
  // deadline, the start after an early dismiss, or Infinity once joined.
  property var remindAt: ({})
  // The meeting the current call belongs to. Fixed when the call starts (or
  // the first time the calendar matches during it) and never re-pointed, so
  // an overrunning call cannot mark the *next* meeting handled.
  property var inCallEvent: null

  // A meeting only enters the bar inside the horizon, so a lead time beyond
  // it could never fire; cap it there so the setting stays honest.
  readonly property int effectiveLead: Math.min(leadMinutes, horizonMinutes)

  // Everything Model needs, gathered once; every Model call reads this.
  readonly property var ctx: ({
    events: events, nowMs: nowMs, inCall: inCall,
    inCallEventId: inCall && inCallEvent ? inCallEvent.id : "",
    meetingStarted: meetingStarted, pulseAtMs: pulseAt,
    horizonMin: horizonMinutes, leadMin: effectiveLead,
    dismissed: dismissed, remindAt: remindAt
  })

  readonly property var meetingState: Model.labelState(ctx)
  readonly property bool urgent: meetingState.kind === "now" || meetingState.kind === "started"
  readonly property bool setupMode: !connected && !teamsWired
  // Reminder cards exist exactly while due: in-call, ended and dismissed
  // meetings drop out on their own, and the 15 s tick re-evaluates snooze
  // deadlines without a timer. One card per due meeting, capped in the model.
  readonly property var reminders: toast ? Model.dueReminders(ctx) : []

  readonly property string statusText: bridgeError ? bridgeError
    : !bridgeAlive ? "Starting bridge…"
    : !connected ? (teamsWired ? "Waiting for Teams for Linux (is it running?)" : "Teams for Linux is not connected yet")
    : events.length === 0 ? "Connected · no calendar received yet"
    : "Connected"

  readonly property string scriptDir: {
    var url = Qt.resolvedUrl("scripts/").toString()
    return url.indexOf("file://") === 0 ? decodeURIComponent(url.slice(7)) : url
  }

  function applyLine(line) {
    var s
    try { s = JSON.parse(line) } catch (e) { return }
    bridgeAlive = true
    if (s.meetingStarted && !meetingStarted) pulseAt = Date.now()
    connected = s.connected === true
    inCall = s.inCall === true
    meetingStarted = s.meetingStarted === true
    bridgeError = s.error || ""
    events = s.events || []
    dismissed = Model.keepKnown(dismissed, events)
    remindAt = Model.keepKnown(remindAt, events)
    nowMs = Date.now()
  }

  // dismissed and remindAt are only ever replaced with a copy: QML emits no
  // change for a var property handed the same object back, and the cards and
  // bar must react at once. These two helpers and applyLine's pruning are the only writers.
  function mapWith(map, id, value) { var m = Object.assign({}, map); m[id] = value; return m }
  function mapWithout(map, id) { var m = Object.assign({}, map); delete m[id]; return m }

  function holdReminder(event, untilMs) {
    if (!event) return
    remindAt = mapWith(remindAt, event.id, untilMs)
  }
  function dismissEvent(event) {
    if (!event) return
    dismissed = mapWith(dismissed, event.id, true)
  }
  function restore(event) {
    if (!event) return
    dismissed = mapWithout(dismissed, event.id)
    remindAt = mapWithout(remindAt, event.id)
  }
  function dismiss() { dismissEvent(meetingState.event) }   // bar middle-click: skip the shown meeting

  // Changing the reminder rule starts over: snoozes and "joined" marks made
  // under the old rule no longer mean anything.
  onToastChanged: remindAt = ({})
  onLeadMinutesChanged: remindAt = ({})

  // state: one entry of `reminders` ({event, kind, minutes}).
  function snooze(state) {
    var m = Model.snoozeMinutes(state)
    if (m > 0) holdReminder(state.event, Date.now() + m * 60000)
  }
  function joinFromCard(event) {
    if (!event) return
    join(event.joinUrl)
    holdReminder(event, Infinity)
  }
  // Dismiss on a card: before the start it only silences the early reminder
  // (the start announces itself); once started it skips the meeting for good.
  function dismissReminder(state) {
    var until = Model.dismissUntil(state)
    if (until === null) dismissEvent(state.event)
    else holdReminder(state.event, until)
  }

  // Once you leave the call its meeting is handled: the bar must not turn
  // urgent again and no card may return for it.
  onInCallChanged: {
    if (inCall) inCallEvent = meetingState.event
    else { dismissEvent(inCallEvent); inCallEvent = null }
  }
  // The calendar may arrive after the call started; adopt the match once, never re-point.
  onMeetingStateChanged: if (inCall && inCallEvent === null && meetingState.event) inCallEvent = meetingState.event

  Loader {
    active: root.reminders.length > 0
    source: Qt.resolvedUrl("ReminderCard.qml")
  }

  // Teams for Linux forwards argv to its running instance and opens meetup-join
  // links in the app (urlHandling.openMeetupJoinInApp defaults to true).
  function join(url) {
    if (!/^https:\/\/teams\.(microsoft\.com|live\.com|cloud\.microsoft)\/\S+$/.test(url || "")) return  // mirrors JOIN_URL in bridge.py
    Quickshell.execDetached(["sh", "-c", 'command -v teams-for-linux >/dev/null 2>&1 && exec teams-for-linux "$1" || exec xdg-open "$1"', "_", url])
  }

  function refreshWired() { wiredProc.running = true }

  Process {
    id: bridge
    // Set before a deliberate stop (settings change) so the exit is not reported as an error.
    property bool restarting: false
    // Set before the service is destroyed so that exit is not started again.
    property bool unloading: false
    command: ["/usr/bin/python3", root.scriptDir + "bridge.py",
              "--port", String(root.mqttPort), "--prefix", root.mqttPrefix, "--poll-minutes", String(root.pollMinutes)]
    running: true
    stdout: SplitParser { onRead: function(line) { root.applyLine(line) } }
    stderr: SplitParser { onRead: function(line) { console.log("teams-bridge: " + line) } }
    onExited: function(code) {
      if (unloading) return
      root.bridgeAlive = false
      root.connected = false
      if (!restarting && !root.bridgeError) root.bridgeError = "bridge exited (" + code + ")"
      restarting = false
      restartTimer.restart()
    }
    onCommandChanged: {
      if (!running) return
      restarting = true
      running = false
      restartTimer.restart()
    }
  }

  Timer { id: restartTimer; interval: root.bridgeRestartDelayMs; onTriggered: if (!bridge.running) bridge.running = true }

  Process {
    id: wiredProc
    command: ["/usr/bin/python3", root.scriptDir + "teams-config.py", "status",
              "--port", String(root.mqttPort), "--prefix", root.mqttPrefix]
    running: true
    stdout: StdioCollector { waitForEnd: true; onStreamFinished: root.teamsWired = String(text).trim() === "connected" }
  }

  // Keep my status: Teams reads "is the machine in use" from a file once its config says so, and deletes
  // that file whenever it quits. holdProc keeps the file in place; presenceProc adds or removes the config keys.
  onKeepPresenceChanged: { holdProc.running = keepPresence; syncPresence() }

  // Runs the config edit the setting asks for, one at a time. Removing waits for holdProc to be gone, so
  // the file cannot be written back after it was deleted. Never during teardown: quitting leaves Teams' config alone.
  function syncPresence() {
    if (bridge.unloading || presenceProc.running) return
    var want = keepPresence ? "presence-on" : "presence-off"
    if (want === presenceProc.applied || (!keepPresence && holdProc.running)) return
    presenceProc.action = want
    presenceProc.running = true
  }

  Process {
    id: holdProc
    command: ["/usr/bin/python3", root.scriptDir + "teams-config.py", "presence-hold"]
    stderr: SplitParser { onRead: function(line) { console.log("teams-presence: " + line) } }
    onExited: {
      if (bridge.unloading) return
      if (root.keepPresence) holdRestartTimer.restart()
      else root.syncPresence()
    }
  }

  Timer { id: holdRestartTimer; interval: root.bridgeRestartDelayMs; onTriggered: if (root.keepPresence) holdProc.running = true }

  Process {
    id: presenceProc
    property string action: "presence-off"
    property string applied: "presence-off"   // off until the setting says otherwise: a load with it off edits nothing
    command: ["/usr/bin/python3", root.scriptDir + "teams-config.py", action]
    stdout: StdioCollector {
      waitForEnd: true
      onStreamFinished: {
        var out = String(text).trim()
        if (out === "changed") root.presenceHint = "Restart Teams for Linux once to apply."
        else if (out === "unchanged") root.presenceHint = ""
      }
    }
    stderr: SplitParser { onRead: function(line) { console.log("teams-presence: " + line) } }
    onExited: function(code) {
      if (code !== 0) root.presenceHint = "Could not edit the Teams for Linux config (see shell log)"
      applied = action
      root.syncPresence()
    }
  }

  Timer { interval: root.tickMs; running: true; repeat: true; onTriggered: root.nowMs = Date.now() }

  Component.onCompleted: Plugin.ServiceRegistry.instance = root
  Component.onDestruction: {
    bridge.unloading = true
    restartTimer.stop()
    bridge.running = false
    holdRestartTimer.stop()
    holdProc.running = false
    if (Plugin.ServiceRegistry.instance === root) Plugin.ServiceRegistry.instance = null
  }
}
