pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

Item {
    id: root

    property bool dark: false
    property color ink: root.dark ? "#E6EDF3" : "#1F2328"
    property color muted: root.dark ? "#94A3B8" : "#64748B"
    property var entries: []

    readonly property int _rowHeight: 27
    readonly property int _entryCount: root.entries ? root.entries.length : 0

    implicitWidth: 280
    implicitHeight: root._entryCount * root._rowHeight
    clip: true

    function stateColor(value) {
        if (value === "ok")
            return root.dark ? "#4ADE80" : "#16A34A";
        if (value === "busy")
            return root.dark ? "#60A5FA" : "#2563EB";
        if (value === "error")
            return root.dark ? "#F87171" : "#DC2626";
        return root.muted;
    }

    Column {
        width: root.width
        spacing: 0

        Repeater {
            model: root.entries && root.entries.length ? root.entries : []

            delegate: RowLayout {
                id: row

                required property var modelData
                readonly property string entryState: modelData && typeof modelData.state === "string" ? modelData.state : "info"
                readonly property string entryTitle: modelData && modelData.title != null ? String(modelData.title) : ""
                readonly property string entryDetail: modelData && modelData.detail != null ? String(modelData.detail) : ""

                width: root.width
                height: root._rowHeight
                spacing: 8

                Rectangle {
                    id: dot

                    property real pulse: 1.0

                    Layout.alignment: Qt.AlignVCenter
                    Layout.preferredWidth: 6
                    Layout.preferredHeight: 6
                    Layout.minimumWidth: 6
                    Layout.minimumHeight: 6

                    radius: 3
                    color: root.stateColor(row.entryState)
                    opacity: row.entryState === "busy" ? dot.pulse : 1.0

                    SequentialAnimation on pulse {
                        running: root.visible && row.entryState === "busy"
                        loops: Animation.Infinite

                        NumberAnimation {
                            from: 1.0
                            to: 0.4
                            duration: 900
                            easing.type: Easing.InOutSine
                        }
                        NumberAnimation {
                            from: 0.4
                            to: 1.0
                            duration: 900
                            easing.type: Easing.InOutSine
                        }
                    }
                }

                Text {
                    Layout.minimumWidth: 0
                    Layout.maximumWidth: root.width * 0.55
                    text: row.entryTitle
                    textFormat: Text.PlainText
                    color: root.ink
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: row.entryDetail
                    textFormat: Text.PlainText
                    color: root.muted
                    font.pixelSize: 12
                    elide: Text.ElideRight
                    ToolTip.visible: hot.hovered && truncated
                    ToolTip.text: text
                    ToolTip.delay: 500
                    HoverHandler { id: hot }
                }
            }
        }
    }
}
