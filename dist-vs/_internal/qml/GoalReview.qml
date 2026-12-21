import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Column {
    id: root

    property var entries: []
    property string caption: "验收结果"
    property bool expanded: false
    property bool dark: false

    readonly property int total: entries ? entries.length : 0
    readonly property int passed: (entries || []).filter(function (e) { return e && e.state === "passed" }).length
    readonly property var theme: dark ? {
        ink: "#E8F0FC", muted: "#A3B8D7", green: "#4ADE80", amber: "#FBBF24", red: "#FB7185",
        dots: { pending: "#5E789E", active: "#FBBF24", passed: "#4ADE80", failed: "#FB7185", unverified: "#FBBF24" }
    } : {
        ink: "#1E293B", muted: "#5B6B80", green: "#15803D", amber: "#B45309", red: "#DC2626",
        dots: { pending: "#B6C2D2", active: "#F59E0B", passed: "#22C55E", failed: "#EF4444", unverified: "#F59E0B" }
    }
    readonly property var stateColors: ({ pending: theme.muted, active: theme.amber, passed: theme.green, failed: theme.red, unverified: theme.amber })
    readonly property var glyphs: ({ pending: "○", active: "●", passed: "✓", failed: "×", unverified: "?" })
    readonly property var labels: ({ pending: "待处理", active: "进行中", passed: "已通过", failed: "未通过", unverified: "待验证" })
    readonly property var dots: {
        var list = entries || [], out = []
        for (var i = 0; i < list.length && i < 5; ++i)
            out.push(theme.dots[stateOf(list[i])] || theme.dots.pending)
        return out
    }

    visible: total > 0
    spacing: expanded && total > 0 ? 8 : 0

    function stateOf(entry) {
        var s = entry && entry.state !== undefined && entry.state !== null ? String(entry.state) : "pending"
        return ["active", "passed", "failed", "unverified"].indexOf(s) >= 0 ? s : "pending"
    }
    function textOf(value) { return value === undefined || value === null ? "" : String(value) }
    function evidenceOf(entry) {
        var e = entry ? entry.evidence : null
        return Array.isArray(e) ? e.join("\n") : textOf(e)
    }

    component PlainText: Text {
        textFormat: Text.PlainText
    }

    Button {
        id: toggle
        objectName: root.objectName + "Toggle"
        text: root.caption + " " + root.passed + "/" + root.total
        width: root.width
        implicitHeight: Math.max(28, contentItem.implicitHeight + 8)
        leftPadding: 0; rightPadding: 0; topPadding: 4; bottomPadding: 4
        hoverEnabled: true; focusPolicy: Qt.StrongFocus; activeFocusOnTab: true
        background: Item {}
        onClicked: root.expanded = !root.expanded
        Keys.onReturnPressed: root.expanded = !root.expanded
        Keys.onEnterPressed: root.expanded = !root.expanded
        contentItem: RowLayout {
            spacing: 7
            PlainText {
                text: root.caption; color: root.theme.ink
                font.pixelSize: 13; font.bold: true; Layout.alignment: Qt.AlignVCenter
            }
            PlainText {
                text: root.passed + "/" + root.total; color: root.theme.muted
                font.pixelSize: 12; Layout.alignment: Qt.AlignVCenter
            }
            Row {
                spacing: 4; Layout.alignment: Qt.AlignVCenter
                Repeater {
                    model: root.dots
                    delegate: Rectangle { width: 5; height: 5; radius: 2.5; color: modelData }
                }
            }
            Item { Layout.fillWidth: true; Layout.minimumWidth: 4 }
            PlainText {
                text: root.expanded ? "▾" : "▸"
                color: toggle.hovered || toggle.activeFocus ? root.theme.ink : root.theme.muted
                font.pixelSize: 12; Layout.alignment: Qt.AlignVCenter
            }
        }
    }

    Column {
        id: list
        width: root.width
        visible: root.expanded
        spacing: 9

        Repeater {
            model: root.expanded ? root.entries || [] : []
            delegate: Column {
                width: list.width
                spacing: 3
                readonly property var entry: modelData && typeof modelData === "object" ? modelData : ({})
                readonly property string entryState: root.stateOf(entry)
                readonly property color tint: root.stateColors[entryState] || root.theme.muted
                readonly property string entryEvidence: root.evidenceOf(entry)
                RowLayout {
                    width: parent.width
                    spacing: 7
                    PlainText {
                        text: root.glyphs[entryState]; color: tint; font.pixelSize: 12; font.bold: true
                        horizontalAlignment: Text.AlignHCenter; Layout.preferredWidth: 14; Layout.alignment: Qt.AlignVCenter
                    }
                    PlainText {
                        text: root.textOf(entry.title); color: root.theme.ink; font.pixelSize: 13; wrapMode: Text.Wrap
                        Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter
                    }
                    PlainText {
                        text: root.labels[entryState]; color: tint; font.pixelSize: 12; Layout.alignment: Qt.AlignVCenter
                    }
                }
                TextEdit {
                    visible: entryEvidence.length > 0
                    width: parent.width; height: contentHeight; leftPadding: 21
                    font.family: "Microsoft YaHei UI"
                    text: entryEvidence
                    textFormat: TextEdit.PlainText
                    readOnly: true; selectByMouse: true; persistentSelection: true; activeFocusOnPress: true
                    wrapMode: TextEdit.WrapAnywhere
                    color: root.theme.muted; font.pixelSize: 12
                    selectionColor: root.dark ? "#2D5D9F" : "#BFDBFE"
                    selectedTextColor: root.dark ? "#FFFFFF" : "#0F172A"
                }
            }
        }
    }
}
