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
        "thinking":  { color: "#d29922", text: "Thinking…",                    hint: "" },
        "speaking":  { color: "#58a6ff", text: "Speaking…",                    hint: "tap Right Ctrl to interrupt" },
        "nothing":   { color: "#a371f7", text: "Didn't hear anything",         hint: "tap Right Ctrl to try again" }
    })
    readonly property var look: looks[tutorState] || looks["loading"]

    anchors.bottom: true
    margins.bottom: 28
    implicitWidth: Math.max(pill.width, card.visible ? card.width : 0)
    implicitHeight: pill.height + (card.visible ? card.height + 10 : 0)

    // Pending approval (written by approval_mcp.py), or null.
    property var approval: null
    readonly property string approveScript: Quickshell.env("HOME") + "/claude/tutor/approve"
    color: "transparent"
    exclusionMode: ExclusionMode.Ignore
    WlrLayershell.layer: WlrLayer.Overlay
    WlrLayershell.namespace: "voice-tutor"
    WlrLayershell.keyboardFocus: WlrKeyboardFocus.None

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
            const parts = (stateFile.text() || "").trim().split(" ")
            const age = Date.now() / 1000 - Number(parts[1] || 0)
            if (parts.length === 2 && age < 4) {
                win.misses = 0
                win.tutorState = parts[0]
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
        anchors.bottom: pill.top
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
                text: card.danger ? "⚠  Approval needed (press a key or click)" : "Approval needed"
                color: card.danger ? "#f85149" : "#d29922"
                font.pixelSize: 14
                font.bold: true
            }
            Text {
                width: parent.width
                text: win.approval ? win.approval.summary : ""
                color: "#e6edf3"
                font.family: "monospace"
                font.pixelSize: 14
                wrapMode: Text.WrapAnywhere
                maximumLineCount: 6
                elide: Text.ElideRight
            }
            Text {
                width: parent.width
                visible: !!win.approval && !!win.approval.detail
                text: win.approval ? win.approval.detail : ""
                color: "#9ba3ad"
                font.pixelSize: 12
                wrapMode: Text.Wrap
                maximumLineCount: 2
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

    Rectangle {
        id: pill
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        width: row.implicitWidth + 32
        height: 44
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
                             || win.tutorState === "thinking"
                    loops: Animation.Infinite
                    onRunningChanged: if (!running) dot.opacity = 1
                    NumberAnimation { to: 0.25; duration: win.tutorState === "thinking" ? 350 : 600 }
                    NumberAnimation { to: 1.0;  duration: win.tutorState === "thinking" ? 350 : 600 }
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
                visible: win.look.hint !== ""
                text: "· " + win.look.hint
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
