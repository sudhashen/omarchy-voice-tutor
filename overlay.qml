// Voice tutor status overlay - run with: qs -p overlay.qml
// Shows what the tutor is doing; click it to talk/send (same as tapping Right Ctrl).
// It quits by itself when the tutor's heartbeat stops, so "no overlay" = "tutor not running".
import Quickshell
import Quickshell.Io
import Quickshell.Wayland
import QtQuick

PanelWindow {
    id: win

    readonly property string runDir: Quickshell.env("XDG_RUNTIME_DIR") + "/voice-tutor"
    readonly property string pttScript: Quickshell.env("HOME") + "/claude/tutor/ptt"
    property string tutorState: "loading"
    property int misses: 0

    readonly property var looks: ({
        "loading":   { color: "#8a8f98", text: "Voice tutor · starting…",      hint: "" },
        "ready":     { color: "#3fb950", text: "Ready",                        hint: "tap Right Ctrl to talk" },
        "listening": { color: "#f85149", text: "Listening…",                   hint: "tap Right Ctrl to send" },
        "transcribing": { color: "#e3b341", text: "Transcribing your words…",  hint: "" },
        "thinking":  { color: "#d29922", text: "Thinking…",                    hint: "" },
        "speaking":  { color: "#58a6ff", text: "Speaking…",                    hint: "tap Right Ctrl to interrupt" },
        "nothing":   { color: "#a371f7", text: "Didn't hear anything",         hint: "tap Right Ctrl to try again" }
    })
    readonly property var look: looks[tutorState] || looks["loading"]
    // When the current state began (third field of the state file), to count seconds
    // while it works so a long wait never looks like a freeze.
    property real stateSince: 0
    readonly property bool working: tutorState === "transcribing" || tutorState === "thinking"
    readonly property string hintText: {
        if (win.working && win.stateSince > 0) {
            const s = Math.max(0, Math.round(win.now - win.stateSince))
            return s < 60 ? s + "s" : Math.floor(s / 60) + "m " + (s % 60) + "s"
        }
        return win.look.hint
    }

    anchors.bottom: true
    margins.bottom: 28
    implicitWidth: Math.max(pill.width, card.visible ? card.width : 0, notesBox.visible ? notesBox.width : 0,
                            statusBar.visible ? statusBar.width : 0, pwCard.visible ? pwCard.width : 0,
                            noticeCard.visible ? noticeCard.width : 0, syncCard.visible ? syncCard.width : 0)
    implicitHeight: pill.height + (card.visible ? card.height + 10 : 0)
                    + (noticeCard.visible ? noticeCard.height + 10 : 0)
                    + (syncCard.visible ? syncCard.height + 10 : 0)
                    + (pwCard.visible ? pwCard.height + 10 : 0)
                    + (notesBox.visible ? notesBox.height + 10 : 0)
                    + (statusBar.visible ? statusBar.height + 8 : 0)

    // Model, context and plan usage (written by claude_shim.py), or {}.
    property var status: ({})
    // The state pill and status line now live in the top bar (dhashen.voicetutor plugin).
    // Set true to bring the always-on bottom pill back.
    property bool showPill: false
    // The window exists only while there is a card or notes to show.
    // Bound to the data, NOT to card.visible etc: a child of a hidden window always reports
    // visible == false, so the window could never show itself again (2026-12-20: an approval
    // waited unseen and the tutor looked stuck on "thinking").
    visible: showPill || approval !== null || askpass !== null || notice !== null || syncReview !== null
             || (notes.length > 0 && (tutorState === "thinking" || tutorState === "speaking"))
    property string server: ""   // "workstation" or "laptop" (written by voice-server.sh)
    property real now: Date.now() / 1000

    function fmtTokens(n) {
        if (n >= 1000000) return (n / 1000000).toFixed(n % 1000000 ? 1 : 0) + "M"
        if (n >= 1000) return Math.round(n / 1000) + "k"
        return String(n || 0)
    }
    function fmtLeft(epoch) {   // seconds until epoch -> "0h55m" / "3d4h"
        let s = Math.max(0, Math.round((epoch || 0) - win.now))
        const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60)
        return d > 0 ? d + "d" + h + "h" : h + "h" + (m < 10 ? "0" : "") + m + "m"
    }
    function pctColor(p) { return p >= 80 ? "#f85149" : p >= 60 ? "#d29922" : "#3fb950" }
    function colored(p) { return "<font color='" + pctColor(p) + "'>" + p + "%</font>" }
    readonly property string statusText: {
        const st = win.status, parts = []
        const dim = t => "<font color='#7d8590'>" + t + "</font>"
        if (win.server === "workstation") parts.push("<font color='#3fb950'>speech: workstation GPU</font>")
        else if (win.server === "laptop") parts.push("<font color='#d29922'>speech: laptop</font>")
        if (st.model) parts.push(st.model)
        if (st.ctx) {
            const size = st.ctx_size || 200000
            parts.push("context " + win.colored(Math.round(st.ctx * 100 / size)) + " "
                       + dim(win.fmtTokens(st.ctx) + " / " + win.fmtTokens(size)))
        }
        if (st.five !== undefined)
            parts.push("5h " + win.colored(st.five) + " " + dim("resets in " + win.fmtLeft(st.five_reset)))
        if (st.week !== undefined)
            parts.push("week " + win.colored(st.week) + " " + dim("resets in " + win.fmtLeft(st.week_reset)))
        return parts.join("<font color='#484f58'>  │  </font>")
    }

    // What Claude is doing this turn (written by claude_shim.py): [{kind, text}], newest last.
    property var notes: []
    readonly property var noteIcons: ({ "note": "💭", "read": "📖", "search": "🔍", "run": "⚙️",
                                        "edit": "✏️", "web": "🌐", "error": "⚠️", "agent": "🧠" })

    // Pending approval (written by approval_mcp.py), or null.
    property var approval: null
    // An action that is running without asking (policy.py "free" tier): shown for a few
    // seconds so you can see what is being done and why. Written by approval_mcp.py.
    property var notice: null
    readonly property int noticeSeconds: 7
    readonly property string approveScript: Quickshell.env("HOME") + "/claude/tutor/approve"
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "voice-tutor"
    // Take the keyboard only while the sudo password card is open.
    // ... or while the user has chosen to type on the "publishing" card.
    WlrLayershell.keyboardFocus: (win.askpass || win.syncTyping) ? WlrKeyboardFocus.Exclusive : WlrKeyboardFocus.None

    // A change about to be published to GitHub with its reason (written by autosync.sh), or null.
    property var syncReview: null
    property bool syncTyping: false
    property string syncAnswered: ""   // hide the card at once after answering
    readonly property string syncAnswer: Quickshell.env("HOME") + "/claude/tutor/sync-answer"
    function answerSync(action, text) {
        if (!win.syncReview) return
        syncProc.command = text ? [win.syncAnswer, action, text] : [win.syncAnswer, action]
        syncProc.running = true
        if (action !== "hold") { win.syncAnswered = win.syncReview.id; win.syncReview = null; win.syncTyping = false }
    }
    function startTyping() {   // stop the countdown first, then take the keyboard
        if (win.syncReview && !win.syncReview.held && win.syncReview.mode === "review") win.answerSync("hold", "")
        win.syncTyping = true
        syncInput.forceActiveFocus()
    }
    Process { id: syncProc }
    FileView {
        id: syncFile
        path: Quickshell.env("HOME") + "/.local/state/voice-tutor/sync-review.json"
        blockLoading: true
        printErrors: false
    }

    // Pending sudo password request (written by ./askpass), or null.
    property var askpass: null
    property string answeredId: ""   // hide the card at once after answering
    property string pendingReply: ""
    readonly property string askpassReply: Quickshell.env("HOME") + "/claude/tutor/askpass-reply"

    function answerAskpass(ok) {
        if (!win.askpass) return
        win.pendingReply = ok ? "1" + pwInput.text + "\n" : "0\n"
        pwInput.text = ""
        replyProc.command = [win.askpassReply, win.askpass.fifo]
        win.answeredId = win.askpass.id
        win.askpass = null
        replyProc.running = true
    }

    FileView {
        id: stateFile
        path: win.runDir + "/state"
        blockLoading: true
        printErrors: false
    }

    Process {
        id: toggle
        command: [win.pttScript, "toggle"]
    }

    FileView {
        id: approvalFile
        path: win.runDir + "/approval.json"
        blockLoading: true
        printErrors: false
    }

    FileView {
        id: noticeFile
        path: win.runDir + "/notice.json"
        blockLoading: true
        printErrors: false
    }

    FileView {
        id: notesFile
        path: win.runDir + "/notes"
        blockLoading: true
        printErrors: false
    }

    FileView {
        id: serverFile
        path: win.runDir + "/server"
        blockLoading: true
        printErrors: false
    }

    FileView {
        id: statusFile
        path: win.runDir + "/status.json"
        blockLoading: true
        printErrors: false
    }

    FileView {
        id: askpassFile
        path: win.runDir + "/askpass.json"
        blockLoading: true
        printErrors: false
    }

    // Hands the answer to askpass over its FIFO via stdin (never on a command line).
    Process {
        id: replyProc
        stdinEnabled: true
        onStarted: {
            write(win.pendingReply)
            win.pendingReply = ""
            stdinEnabled = false   // EOF
        }
        onExited: stdinEnabled = true
    }

    Process { id: allowProc; command: [win.approveScript, "yes"] }
    Process { id: denyProc;  command: [win.approveScript, "no"] }

    // Poll the state + heartbeat; quit after ~3s without a fresh heartbeat.
    Timer {
        interval: 250
        running: true
        repeat: true
        onTriggered: {
            stateFile.reload()
            approvalFile.reload()
            try {
                const a = (approvalFile.text() || "").trim()
                win.approval = a ? JSON.parse(a) : null
            } catch (e) {
                win.approval = null
            }
            win.now = Date.now() / 1000
            syncFile.reload()
            try {
                const r = JSON.parse((syncFile.text() || "").trim() || "null")
                win.syncReview = (r && r.id !== win.syncAnswered) ? r : null
            } catch (e) {
                win.syncReview = null
            }
            if (win.syncReview === null && win.syncTyping) { win.syncTyping = false; syncInput.text = "" }
            noticeFile.reload()
            try {
                const n = JSON.parse((noticeFile.text() || "").trim() || "null")
                win.notice = (n && win.now - n.since < win.noticeSeconds) ? n : null
            } catch (e) {
                win.notice = null
            }
            askpassFile.reload()
            try {
                const r = JSON.parse((askpassFile.text() || "").trim() || "null")
                const live = r && r.id !== win.answeredId && r.expires > win.now
                if (!live) win.askpass = null
                else if (!win.askpass || win.askpass.id !== r.id) win.askpass = r
            } catch (e) {
                win.askpass = null
            }
            serverFile.reload()
            win.server = (serverFile.text() || "").trim()
            statusFile.reload()
            try {
                win.status = JSON.parse((statusFile.text() || "").trim() || "{}")
            } catch (e) {}  // mid-write: keep the last good figures
            notesFile.reload()
            win.notes = (notesFile.text() || "").split("\n").filter(l => l.indexOf("\t") > 0)
                .slice(-6).map(l => {
                    const i = l.indexOf("\t")
                    return { kind: l.slice(0, i), text: l.slice(i + 1) }
                })
            const parts = (stateFile.text() || "").trim().split(" ")
            const age = Date.now() / 1000 - Number(parts[1] || 0)
            if (parts.length >= 2 && age < 4) {
                win.misses = 0
                win.tutorState = parts[0]
                win.stateSince = Number(parts[2] || 0)
            } else if (++win.misses > 12) {
                Qt.quit()
            }
        }
    }

    Rectangle {
        id: card
        visible: win.approval !== null
        readonly property bool danger: !!win.approval && win.approval.level === "danger"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: notesBox.visible ? notesBox.top : statusBar.visible ? statusBar.top : pill.top
        anchors.bottomMargin: 10
        width: Math.min(760, Math.max(420, body.implicitWidth + 40))
        height: body.implicitHeight + 32
        radius: 14
        color: "#f2161b22"
        border.color: danger ? "#f85149" : "#d29922"
        border.width: 2

        Column {
            id: body
            anchors.centerIn: parent
            width: card.width - 40
            spacing: 10

            Text {
                width: parent.width
                text: (card.danger ? "⚠  Your OK is needed (press a key or click)" : "Your OK is needed")
                      + (win.approval && win.approval.why ? " because " + win.approval.why : "")
                color: card.danger ? "#f85149" : "#d29922"
                font.pixelSize: 14
                font.bold: true
                wrapMode: Text.Wrap
            }
            Text {   // what and why, in plain words
                width: parent.width
                text: win.approval ? (win.approval.title || win.approval.summary || "") : ""
                color: "#e6edf3"
                font.pixelSize: 16
                wrapMode: Text.Wrap
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            Text {   // the exact command or file, small print
                width: parent.width
                visible: !!win.approval && !!win.approval.command
                text: win.approval ? (win.approval.command || "") : ""
                color: "#9ba3ad"
                font.family: "monospace"
                font.pixelSize: 12
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 5
                elide: Text.ElideRight
            }
            Row {
                spacing: 12
                Rectangle {
                    width: allowText.implicitWidth + 28; height: 34; radius: 8
                    color: allowMouse.containsMouse ? "#2ea043" : "#238636"
                    Text { id: allowText; anchors.centerIn: parent; color: "white"; font.bold: true
                           text: "Allow  (Super+Alt+Y)" }
                    MouseArea { id: allowMouse; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor; onClicked: allowProc.running = true }
                }
                Rectangle {
                    width: denyText.implicitWidth + 28; height: 34; radius: 8
                    color: denyMouse.containsMouse ? "#da3633" : "#b62324"
                    Text { id: denyText; anchors.centerIn: parent; color: "white"; font.bold: true
                           text: "Deny  (Super+Alt+N)" }
                    MouseArea { id: denyMouse; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor; onClicked: denyProc.running = true }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: !card.danger
                    text: "or say yes / no"
                    color: "#9ba3ad"
                    font.pixelSize: 12
                }
            }
        }
    }

    // "Publishing to GitHub": the reason for a change, shown before it is published.
    // With a reason it publishes by itself when the countdown ends; with none it waits for one.
    Rectangle {
        id: syncCard
        readonly property bool need: !!win.syncReview && win.syncReview.mode === "need"
        readonly property bool held: !!win.syncReview && win.syncReview.held
        readonly property int secsLeft: win.syncReview ? Math.max(0, Math.ceil(win.syncReview.deadline - win.now)) : 0
        visible: win.syncReview !== null && win.askpass === null
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: card.visible ? card.top : noticeCard.visible ? noticeCard.top
                        : notesBox.visible ? notesBox.top : statusBar.visible ? statusBar.top : pill.top
        anchors.bottomMargin: 10
        width: 680
        height: syncCol.implicitHeight + 28
        radius: 12
        color: "#f7161b22"
        border.color: need ? "#d29922" : held ? "#8b949e" : "#388bfd"
        border.width: need ? 2 : 1

        Column {
            id: syncCol
            anchors.centerIn: parent
            width: syncCard.width - 36
            spacing: 8

            Text {
                width: parent.width
                text: syncCard.need ? "A change to the tutor has no reason. Why was it made?"
                    : syncCard.held ? "On hold: not published to GitHub until you say so"
                    : "Publishing to GitHub in " + syncCard.secsLeft + " s, with this reason"
                color: syncCard.need ? "#d29922" : syncCard.held ? "#c9d1d9" : "#58a6ff"
                font.pixelSize: 13
                font.bold: true
                wrapMode: Text.Wrap
            }
            Text {
                width: parent.width
                visible: !syncCard.need
                textFormat: Text.PlainText
                text: win.syncReview ? (win.syncReview.why || "") : ""
                color: "#e6edf3"
                font.pixelSize: 15
                wrapMode: Text.Wrap
                maximumLineCount: 7
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                textFormat: Text.PlainText
                text: win.syncReview ? (win.syncReview.count + (win.syncReview.count === 1 ? " file: " : " files: ") + win.syncReview.files)
                                       + (syncCard.need && syncCard.secsLeft > 0 ? "\nIf nobody answers, a guessed reason is used in "
                                          + Math.ceil(syncCard.secsLeft / 60) + " min." : "") : ""
                color: "#9ba3ad"
                font.family: "monospace"
                font.pixelSize: 11
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            Rectangle {
                visible: win.syncTyping
                width: parent.width
                height: 36
                radius: 8
                color: "#0d1117"
                border.color: "#58a6ff"
                border.width: 1
                TextInput {
                    id: syncInput
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    verticalAlignment: TextInput.AlignVCenter
                    color: "#e6edf3"
                    font.pixelSize: 14
                    clip: true
                    maximumLength: 500
                    function send() { const t = text.trim(); if (t) { text = ""; win.answerSync("add", t) } }
                    Keys.onReturnPressed: send()
                    Keys.onEnterPressed: send()
                    Keys.onEscapePressed: { text = ""; win.syncTyping = false }
                }
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    visible: syncInput.text === ""
                    text: syncCard.need ? "Type the reason, then Enter (Esc to stop typing)"
                                        : "Type what to add, then Enter (Esc to stop typing)"
                    color: "#6e7681"
                    font.pixelSize: 13
                }
            }
            Row {
                spacing: 10
                Repeater {
                    model: [
                        { label: "Publish now", act: "ok", show: !syncCard.need, bg: "#238636", hover: "#2ea043" },
                        { label: syncCard.need ? "Type the reason" : "Add to the reason", act: "type", show: !win.syncTyping, bg: "#1f6feb", hover: "#388bfd" },
                        { label: "Hold", act: "hold", show: !syncCard.need && !syncCard.held, bg: "#30363d", hover: "#484f58" }
                    ]
                    Rectangle {
                        required property var modelData
                        visible: modelData.show
                        width: btnText.implicitWidth + 26; height: 30; radius: 8
                        color: btnMouse.containsMouse ? modelData.hover : modelData.bg
                        Text { id: btnText; anchors.centerIn: parent; color: "white"; font.bold: true
                               font.pixelSize: 13; text: modelData.label }
                        MouseArea { id: btnMouse; anchors.fill: parent; hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: modelData.act === "type" ? win.startTyping() : win.answerSync(modelData.act, "") }
                    }
                }
            }
        }
    }

    // "Doing this now": an action that runs without asking. No buttons; it fades by itself.
    Rectangle {
        id: noticeCard
        visible: win.notice !== null && win.approval === null && win.askpass === null
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: notesBox.visible ? notesBox.top : statusBar.visible ? statusBar.top : pill.top
        anchors.bottomMargin: 10
        width: 620
        height: noticeCol.implicitHeight + 24
        radius: 12
        color: "#f2161b22"
        border.color: "#388bfd"
        border.width: 1

        Column {
            id: noticeCol
            anchors.centerIn: parent
            width: noticeCard.width - 32
            spacing: 5

            Text {
                text: "Doing this now" + (win.notice && win.notice.backups > 0 ? "  ·  backup kept" : "")
                color: "#58a6ff"
                font.pixelSize: 12
                font.bold: true
            }
            Text {
                width: parent.width
                text: win.notice ? (win.notice.title || "") : ""
                color: "#e6edf3"
                font.pixelSize: 15
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: !!win.notice && !!win.notice.command && win.notice.command !== win.notice.title
                text: win.notice ? (win.notice.command || "") : ""
                color: "#9ba3ad"
                font.family: "monospace"
                font.pixelSize: 11
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 3
                elide: Text.ElideRight
            }
        }
    }

    // sudo password prompt. The password goes straight to sudo via ./askpass-reply.
    Rectangle {
        id: pwCard
        visible: win.askpass !== null
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: card.visible ? card.top : notesBox.visible ? notesBox.top
                        : statusBar.visible ? statusBar.top : pill.top
        anchors.bottomMargin: 10
        width: 560
        height: pwCol.implicitHeight + 32
        radius: 14
        color: "#f7161b22"
        border.color: "#f85149"
        border.width: 2
        onVisibleChanged: if (visible) pwInput.forceActiveFocus()

        Column {
            id: pwCol
            anchors.centerIn: parent
            width: pwCard.width - 40
            spacing: 10

            Text {
                text: "🔒  Password needed for sudo"
                color: "#f85149"
                font.pixelSize: 14
                font.bold: true
            }
            Text {
                width: parent.width
                text: win.askpass ? win.askpass.command : ""
                color: "#e6edf3"
                font.family: "monospace"
                font.pixelSize: 13
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 4
                elide: Text.ElideRight
            }
            Rectangle {
                width: parent.width
                height: 36
                radius: 8
                color: "#0d1117"
                border.color: pwInput.activeFocus ? "#58a6ff" : "#30363d"
                border.width: 1
                TextInput {
                    id: pwInput
                    anchors.fill: parent
                    anchors.leftMargin: 12
                    anchors.rightMargin: 12
                    verticalAlignment: TextInput.AlignVCenter
                    echoMode: TextInput.Password
                    passwordCharacter: "•"
                    color: "#e6edf3"
                    font.pixelSize: 15
                    focus: true
                    Keys.onReturnPressed: win.answerAskpass(true)
                    Keys.onEnterPressed: win.answerAskpass(true)
                    Keys.onEscapePressed: win.answerAskpass(false)
                }
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    visible: pwInput.text === ""
                    text: win.askpass ? win.askpass.prompt : ""
                    color: "#6e7681"
                    font.pixelSize: 13
                }
            }
            Row {
                spacing: 12
                Rectangle {
                    width: okText.implicitWidth + 28; height: 32; radius: 8
                    color: okMouse.containsMouse ? "#2ea043" : "#238636"
                    Text { id: okText; anchors.centerIn: parent; color: "white"; font.bold: true
                           text: "Continue  (Enter)" }
                    MouseArea { id: okMouse; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor; onClicked: win.answerAskpass(true) }
                }
                Rectangle {
                    width: cancelText.implicitWidth + 28; height: 32; radius: 8
                    color: cancelMouse.containsMouse ? "#da3633" : "#b62324"
                    Text { id: cancelText; anchors.centerIn: parent; color: "white"; font.bold: true
                           text: "Cancel  (Esc)" }
                    MouseArea { id: cancelMouse; anchors.fill: parent; hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor; onClicked: win.answerAskpass(false) }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "goes straight to sudo; Claude never sees it"
                    color: "#7d8590"
                    font.pixelSize: 11
                }
            }
        }
    }

    // Working notes and steps while it thinks (never spoken), like Claude Code's terminal view.
    Rectangle {
        id: notesBox
        visible: win.notes.length > 0 && (win.tutorState === "thinking" || win.tutorState === "speaking")
                 // (not while transcribing: the notes still showing then belong to the previous turn)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: statusBar.visible ? statusBar.top : pill.top
        anchors.bottomMargin: 10
        width: 620
        height: notesCol.implicitHeight + 24
        radius: 14
        color: "#f2161b22"
        border.color: "#30363d"
        border.width: 1

        Column {
            id: notesCol
            anchors.centerIn: parent
            width: notesBox.width - 28
            spacing: 6

            Repeater {
                model: win.notes
                Row {
                    required property var modelData
                    required property int index
                    width: notesCol.width
                    spacing: 8
                    // Older lines fade so the newest step stands out.
                    opacity: index === win.notes.length - 1 ? 1.0 : 0.6
                    Text {
                        text: win.noteIcons[modelData.kind] || "•"
                        font.pixelSize: 13
                    }
                    Text {
                        width: parent.width - 28
                        text: modelData.text
                        color: modelData.kind === "note" ? "#e6edf3"
                             : modelData.kind === "error" ? "#f85149" : "#9ba3ad"
                        font.pixelSize: 13
                        font.italic: modelData.kind === "note"
                        font.family: modelData.kind === "note" ? "" : "monospace"
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }

    // Always-on plan status, like the terminal's status line.
    Rectangle {
        id: statusBar
        visible: win.showPill && win.statusText !== "" && win.tutorState !== "loading"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: pill.top
        anchors.bottomMargin: 8
        width: statusLine.implicitWidth + 28
        height: 28
        radius: 14
        color: "#f2161b22"
        border.color: "#30363d"
        border.width: 1

        Text {
            id: statusLine
            anchors.centerIn: parent
            text: win.statusText
            textFormat: Text.StyledText
            color: "#c9d1d9"
            font.pixelSize: 12
            font.family: "monospace"
        }
    }

    Rectangle {
        id: pill
        visible: win.showPill
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        width: row.implicitWidth + 32
        height: win.showPill ? 44 : 0
        radius: height / 2
        color: "#e6161b22"
        border.color: win.look.color
        border.width: 2

        Behavior on border.color { ColorAnimation { duration: 200 } }

        Row {
            id: row
            anchors.centerIn: parent
            spacing: 10

            Rectangle {
                id: dot
                width: 14; height: 14; radius: 7
                anchors.verticalCenter: parent.verticalCenter
                color: win.look.color
                Behavior on color { ColorAnimation { duration: 200 } }

                // Pulse while listening or speaking so "live" is obvious at a glance.
                SequentialAnimation on opacity {
                    running: win.tutorState === "listening" || win.tutorState === "speaking"
                             || win.working
                    loops: Animation.Infinite
                    onRunningChanged: if (!running) dot.opacity = 1
                    NumberAnimation { to: 0.25; duration: win.working ? 350 : 600 }
                    NumberAnimation { to: 1.0;  duration: win.working ? 350 : 600 }
                }
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: win.look.text
                color: "#e6edf3"
                font.pixelSize: 15
                font.bold: true
            }

            Text {
                anchors.verticalCenter: parent.verticalCenter
                visible: win.hintText !== ""
                text: "· " + win.hintText
                color: "#9ba3ad"
                font.pixelSize: 13
            }
        }

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: toggle.running = true
        }
    }
}
