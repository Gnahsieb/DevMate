import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// A history row only requests its protected journal when the reader opens it.
Column {
    id: root
    property var entries: []
    property var agent: null
    property string runKey: ""
    property int stepCount: 0
    property bool running: false
    property bool dark: false
    property bool expanded: false
    property int openIndex: -1
    property bool loading: false
    readonly property int count: entries.length || stepCount
    readonly property var recent: entries.length ? entries[entries.length-1] : ({})
    readonly property int first: expanded ? 0 : Math.max(0, entries.length-2)
    readonly property int completed: count - ((running && recent.state === "busy") ? 1 : 0)
    readonly property string summaryTitle: loading ? "正在读取执行过程…" :
        completed > 0 ? "已执行 " + completed + " 步" : "执行过程"
    spacing: 2
    height: implicitHeight
    readonly property color _cFg: dark ? "#DCE7F5" : "#46515E"
    readonly property color _cMuted: dark ? "#96A9C1" : "#7C8794"
    readonly property color _cHint: dark ? "#8096B1" : "#8E99A6"
    readonly property color _cHover: dark ? Qt.rgba(1, 1, 1, 0.07) : Qt.rgba(0, 0, 0, 0.045)
    readonly property color _cLogBg: dark ? Qt.rgba(1, 1, 1, 0.045) : Qt.rgba(0, 0, 0, 0.03)
    readonly property color _cLogBorder: dark ? Qt.rgba(1, 1, 1, 0.10) : Qt.rgba(0, 0, 0, 0.08)
    readonly property color _cLogFg: dark ? "#C9D8EB" : "#3F4B59"
    readonly property color _cAccent: dark ? "#6FB4FF" : "#2F7BE6"
    readonly property color _cOk: dark ? "#57C98B" : "#2E9D67"
    readonly property color _cErr: dark ? "#FF7B72" : "#D6574F"
    readonly property color _cInfo: dark ? "#7F95B0" : "#9AA4B0"
    readonly property color _cSelBg: dark ? "#2D5585" : "#BBD9FF"
    readonly property color _cSelFg: dark ? "#FFFFFF" : "#142033"

    function stateColor(state) {
        if (state === "busy")
            return _cAccent
        if (state === "ok")
            return _cOk
        if (state === "error")
            return _cErr
        return _cInfo
    }


    onExpandedChanged: {
        openIndex = -1
        if (expanded && runKey && !entries.length && agent && !loading) {
            loading = true
            agent.loadTrace(runKey)
        }
    }
    Connections {
        target: root.agent
        function onTraceReady(key, items) {
            if (key !== root.runKey) return
            root.entries = items
            root.loading = false
        }
    }
    AbstractButton {
        id: toggle
        objectName: "toggleTrace"
        width: Math.min(parent.width, summary.implicitWidth + 28)
        height: 27
        hoverEnabled: true
        text: root.summaryTitle
        onClicked: root.expanded = !root.expanded
        background: Rectangle { radius: 6; color: toggle.hovered || toggle.visualFocus ? root._cHover : "transparent" }
        contentItem: RowLayout {
            spacing: 8
            Text {
                id: summary
                Layout.maximumWidth: Math.max(28, root.width - 32)
                text: toggle.text; textFormat: Text.PlainText; color: root._cMuted
                font.pixelSize: 13; elide: Text.ElideRight
            }
            Text {
                text: root.expanded ? "\uE70D" : "\uE76C"
                font.family: "Segoe MDL2 Assets"; font.pixelSize: 10
                color: root._cHint
            }
            Item { Layout.fillWidth: true }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    Column {
        id: list
        width: parent.width; spacing: 2
        visible: root.running || root.expanded
        Repeater {
            model: list.visible ? Math.max(0, root.entries.length - root.first) : 0
            delegate: Column {
                id: row
                required property int index
                readonly property int n: index + root.first
                readonly property var entry: root.entries[n] || ({})
                readonly property bool hasLog: !!entry.output
                width: list.width
                spacing: 3
                AbstractButton {
                    id: action
                    objectName: "traceRow" + row.n
                    width: parent.width
                    height: 25; hoverEnabled: true
                    focusPolicy: row.hasLog ? Qt.StrongFocus : Qt.NoFocus
                    Accessible.name: (row.entry.title || "") + " " + (row.entry.detail || "")
                    ToolTip.visible: hovered && (title.truncated || detail.truncated)
                    ToolTip.text: (row.entry.title || "") + "  " + (row.entry.detail || "")
                    ToolTip.delay: 450
                    onClicked: if (row.hasLog) root.openIndex = root.openIndex === row.n ? -1 : row.n
                    background: Rectangle {
                        radius: 6; color: (action.hovered && row.hasLog) || action.visualFocus ? root._cHover : "transparent"
                    }
                    contentItem: RowLayout {
                        spacing: 9
                        Rectangle {
                            Layout.leftMargin: 4; implicitWidth: 6; implicitHeight: 6; radius: 3
                            color: root.stateColor(row.entry.state || "info")
                        }
                        Text {
                            id: title; color: root._cFg; font.pixelSize: 13
                            Layout.maximumWidth: row.width * (row.entry.detail ? 0.52 : 0.83)
                            text: row.entry.title || ""; textFormat: Text.PlainText; elide: Text.ElideRight
                        }
                        Text {
                            id: detail; color: root._cMuted; font.pixelSize: 12
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: row.entry.detail || ""; textFormat: Text.PlainText; elide: Text.ElideMiddle
                        }
                        Text {
                            visible: row.hasLog
                            Layout.rightMargin: 5
                            text: root.openIndex === row.n ? "收起" : "输出"
                            font.pixelSize: 12; color: root._cMuted
                        }
                    }
                    HoverHandler { cursorShape: row.hasLog ? Qt.PointingHandCursor : Qt.ArrowCursor }
                }
                Loader {
                    width: parent.width-16; x: 16
                    active: row.hasLog && root.openIndex === row.n
                    visible: active
                    sourceComponent: Rectangle {
                        implicitHeight: Math.min(186, Math.max(38, logArea.contentHeight + 18))
                        color: root._cLogBg; border.color: root._cLogBorder; radius: 8
                        ScrollView {
                            id: logs; anchors.fill: parent; anchors.margins: 8; clip: true
                            contentWidth: availableWidth
                            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                            TextArea {
                                id: logArea
                                objectName: "traceOutput" + row.n
                                width: Math.max(20, logs.availableWidth-8)
                                text: row.entry.output || ""; textFormat: TextEdit.PlainText
                                readOnly: true; selectByMouse: true; persistentSelection: true
                                wrapMode: TextEdit.Wrap
                                color: root._cLogFg; selectionColor: root._cSelBg; selectedTextColor: root._cSelFg
                                font.family: "Consolas"; font.pixelSize: 12
                                padding: 0; background: null
                            }
                        }
                    }
                }
            }
        }
    }
}
