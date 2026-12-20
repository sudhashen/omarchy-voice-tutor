import QtQuick
import Quickshell
import qs.Ui
import qs.Commons
import qs.Commons as Commons

// Voice tutor status for the bar. Files are watched (event-driven); the only timer is a
// 3 s check that the tutor's heartbeat is still fresh, which re-reads only while it is stale.
BarWidget {
  id: root
  moduleName: "dhashen.voicetutor"

  readonly property string runDir: Quickshell.env("XDG_RUNTIME_DIR") + "/voice-tutor"
  WatchedFile { id: stateFile;  path: root.runDir + "/state" }
  WatchedFile { id: serverFile; path: root.runDir + "/server" }
  WatchedFile { id: statusFile; path: root.runDir + "/status.json" }

  property real now: Date.now() / 1000
  // When the tutor restarts, its folder is deleted and made again, and a file watch does not
  // survive that (2026-12-20: the bar said "Tutor off" while it was running). So whenever the
  // heartbeat looks stale, read the files again; that also sets the watches up afresh.
  Timer {
    interval: 3000; running: true; repeat: true
    onTriggered: {
      root.now = Date.now() / 1000
      if (!root.alive) { stateFile.reread(); serverFile.reread(); statusFile.reread() }
    }
  }

  readonly property var stateParts: String(stateFile.text).trim().split(" ")
  readonly property bool alive: stateParts.length >= 2 && (now - Number(stateParts[1] || 0)) < 8
  readonly property string tutorState: alive ? stateParts[0] : "off"
  readonly property string server: String(serverFile.text).trim()
  readonly property var status: { try { return JSON.parse(String(statusFile.text).trim() || "{}") } catch (e) { return {} } }

  readonly property var names: ({ loading: "Starting", ready: "Ready", listening: "Listening",
    transcribing: "Transcribing", thinking: "Thinking", speaking: "Speaking",
    nothing: "Heard nothing", off: "Tutor off" })
  readonly property color stateColor: {
    switch (tutorState) {
      case "listening": return Commons.Color.urgent
      case "transcribing": case "thinking": case "nothing": return Commons.Color.warning
      case "speaking": return Commons.Color.accent
      case "off": case "loading": return Commons.Color.muted
      default: return Commons.Color.bar.text
    }
  }

  function pct(n, d) { return Math.round((n || 0) * 100 / (d || 1)) }
  function timeLeft(epoch) {
    var s = Math.max(0, Math.round((epoch || 0) - now)), d = Math.floor(s / 86400),
        h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60)
    return d > 0 ? d + "d " + h + "h" : h + "h " + m + "m"
  }

  readonly property string serverLabel: server === "workstation" ? "GPU" : server === "laptop" ? "Laptop" : ""
  readonly property string usage: {
    if (!alive) return ""
    var p = []
    p.push("ctx " + pct(status.ctx, status.ctx_size || 200000) + "%")
    if (status.five !== undefined) p.push("5h " + status.five + "%")
    if (status.week !== undefined) p.push("wk " + status.week + "%")
    if (status.apify_usd !== undefined) p.push("apify $" + status.apify_usd.toFixed(2) + "/" + (status.apify_cap || 5))
    return p.join(" ")
  }
  readonly property string label: !alive ? names.off
    : [names[tutorState] || tutorState, serverLabel, status.model || "", usage].filter(function(s) { return s }).join(" · ")

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  TextMetrics { id: metrics; font.family: button.fontFamily; font.pixelSize: button.fontSize; text: root.label }

  BarIconButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: "󰔊"
    labelText: root.label
    fixedWidth: vertical ? -1 : slotSize + metrics.advanceWidth + Style.space(4) + 6
    foreground: root.server === "laptop" && root.alive ? Commons.Color.warning : root.stateColor
    active: root.tutorState === "listening" || root.tutorState === "speaking"
    tooltipText: !root.alive ? "Voice tutor is not running"
      : "Speech runs on the " + (root.server === "workstation" ? "workstation GPU" : root.server === "laptop" ? "laptop (fallback)" : "unknown server")
        + "\nModel: " + (root.status.model || "?")
        + "\nContext: " + (root.status.ctx || 0) + " / " + (root.status.ctx_size || 0) + " tokens"
        + "\n5 hour usage " + (root.status.five || 0) + "%, resets in " + root.timeLeft(root.status.five_reset)
        + "\nWeek usage " + (root.status.week || 0) + "%, resets in " + root.timeLeft(root.status.week_reset)
        + (root.status.apify_usd !== undefined ? "\nApify this month $" + root.status.apify_usd.toFixed(2) + " of $" + (root.status.apify_cap || 5) : "")
        + "\nClick to talk or send"
    onPressed: function(b) { root.bar.run(Quickshell.env("HOME") + "/claude/tutor/ptt toggle") }
  }
}
