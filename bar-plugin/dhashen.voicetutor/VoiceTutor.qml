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
  // Written by tutor/autosync.sh: changes waiting because nobody said why they were made.
  WatchedFile { id: holdFile; path: Quickshell.env("HOME") + "/.local/state/voice-tutor/sync-hold.json" }
  readonly property var hold: { try { return JSON.parse(String(holdFile.text).trim() || "{}") } catch (e) { return {} } }
  readonly property int held: hold.count || 0
  // Also from autosync.sh: changes published to GitHub today, and the page that lists them.
  WatchedFile { id: syncFile; path: Quickshell.env("HOME") + "/.local/state/voice-tutor/sync-status.json" }
  readonly property var sync: { try { return JSON.parse(String(syncFile.text).trim() || "{}") } catch (e) { return {} } }
  readonly property string today: Qt.formatDate(new Date(now * 1000), "yyyy-MM-dd")
  readonly property int pushedToday: sync.date === today ? (sync.today || 0) : 0
  readonly property var git: ({ t: "git " + pushedToday, c: pushedToday > 0 ? cBlue : cQuiet, link: true })
  function openGitHub() {   // only ever a github.com address made of plain characters
    var u = String(sync.url || "")
    if (/^https:\/\/github\.com\/[A-Za-z0-9._\/-]+$/.test(u)) root.bar.run("xdg-open '" + u + "'")
  }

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
  // Colours carry meaning here (which state, how urgent), so they are fixed and do not
  // follow the theme: some themes make "red" and "yellow" shades of green.
  readonly property bool lightBar: { var c = Commons.Color.bar.background; return (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) > 0.6 }
  readonly property color cGood:  lightBar ? "#1a7f37" : "#3fb950"
  readonly property color cWarn:  lightBar ? "#9a6700" : "#e3b341"
  readonly property color cBad:   lightBar ? "#cf222e" : "#ff6b61"
  readonly property color cBlue:  lightBar ? "#0969da" : "#58a6ff"
  readonly property color cPurple: lightBar ? "#8250df" : "#bc8cff"
  readonly property color cQuiet: lightBar ? "#57606a" : "#8b949e"
  readonly property color cPlain: Commons.Color.bar.text
  readonly property color stateColor: {
    switch (tutorState) {
      case "ready": return cGood
      case "listening": return cBad
      case "transcribing": case "nothing": return cWarn
      case "thinking": return cBlue
      case "speaking": return cPurple
      default: return cQuiet
    }
  }
  // Usage: green below 60%, amber from 60%, red from 85%.
  function urgency(p) { return p >= 85 ? cBad : p >= 60 ? cWarn : cGood }

  function pct(n, d) { return Math.round((n || 0) * 100 / (d || 1)) }
  function timeLeft(epoch) {
    var s = Math.max(0, Math.round((epoch || 0) - now)), d = Math.floor(s / 86400),
        h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60)
    return d > 0 ? d + "d " + h + "h" : h + "h " + m + "m"
  }

  readonly property string serverLabel: server === "workstation" ? "GPU" : server === "laptop" ? "Laptop" : ""
  readonly property int ctxPct: pct(status.ctx, status.ctx_size || 200000)
  readonly property real apifyPct: 100 * (status.apify_usd || 0) / (status.apify_cap || 5)
  // The coloured pieces of the label, left to right.
  readonly property var parts: {
    var need = held > 0 ? [{ t: held + (held === 1 ? " change needs" : " changes need") + " a reason", c: cWarn }] : []
    need = [git].concat(need)
    if (!alive) return [{ t: names.off, c: cQuiet }].concat(need)
    var p = [{ t: names[tutorState] || tutorState, c: stateColor }]
    if (serverLabel) p.push({ t: serverLabel, c: server === "laptop" ? cWarn : cPlain })
    if (status.model) p.push({ t: status.model, c: cPlain })
    p.push({ t: "ctx " + ctxPct + "%", c: urgency(ctxPct) })
    if (status.five !== undefined) p.push({ t: "5h " + status.five + "%", c: urgency(status.five) })
    if (status.week !== undefined) p.push({ t: "wk " + status.week + "%", c: urgency(status.week) })
    if (status.apify_usd !== undefined)
      p.push({ t: "apify $" + status.apify_usd.toFixed(2) + "/" + (status.apify_cap || 5), c: urgency(apifyPct) })
    return p.concat(need)
  }

  implicitWidth: vertical ? button.implicitWidth : row.implicitWidth + Style.space(4) + button.implicitWidth
  implicitHeight: button.implicitHeight

  Row {
    id: row
    visible: !root.vertical
    anchors.verticalCenter: parent.verticalCenter
    spacing: Style.space(10)
    Repeater {
      model: root.parts
      Text {
        required property var modelData
        textFormat: Text.PlainText
        text: modelData.t
        color: modelData.c
        font.family: button.fontFamily
        font.pixelSize: button.fontSize
        renderType: Text.NativeRendering
        font.underline: !!modelData.link && linkMouse.containsMouse
        MouseArea {   // "git N" opens GitHub; every other word talks to the tutor
          id: linkMouse
          anchors.fill: parent
          anchors.margins: -4
          hoverEnabled: true
          cursorShape: Qt.PointingHandCursor
          onClicked: modelData.link ? root.openGitHub()
                                    : root.bar.run(Quickshell.env("HOME") + "/claude/tutor/ptt toggle")
        }
      }
    }
  }

  BarIconButton {
    id: button
    anchors.right: parent.right
    anchors.top: parent.top
    anchors.bottom: parent.bottom
    bar: root.bar
    text: "󰔊"
    foreground: root.stateColor
    useActiveColor: false
    tooltipText: !root.alive ? "Voice tutor is not running"
      : "Speech runs on the " + (root.server === "workstation" ? "workstation GPU" : root.server === "laptop" ? "laptop (fallback)" : "unknown server")
        + "\nModel: " + (root.status.model || "?")
        + "\nContext: " + (root.status.ctx || 0) + " / " + (root.status.ctx_size || 0) + " tokens"
        + "\n5 hour usage " + (root.status.five || 0) + "%, resets in " + root.timeLeft(root.status.five_reset)
        + "\nWeek usage " + (root.status.week || 0) + "%, resets in " + root.timeLeft(root.status.week_reset)
        + (root.status.apify_usd !== undefined ? "\nApify this month $" + root.status.apify_usd.toFixed(2) + " of $" + (root.status.apify_cap || 5) : "")
        + (root.held > 0 ? "\nNot yet on GitHub, no reason given: " + (root.hold.files || "") : "")
        + "\nPublished to GitHub today: " + root.pushedToday + " (click \"git\" to open GitHub)"
        + "\nClick to talk or send"
    onPressed: function(b) { root.bar.run(Quickshell.env("HOME") + "/claude/tutor/ptt toggle") }
  }
}
