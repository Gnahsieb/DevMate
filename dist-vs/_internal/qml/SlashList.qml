import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: root

    property var entries: []
    property int selectedIndex: 0
    property bool dark: false
    signal chosen(int position)

    readonly property int rowHeight: 42
    readonly property int rowPadding: 6
    readonly property int maxVisibleRows: 6
    readonly property int itemCount: entries && entries.length !== undefined ? entries.length : 0

    readonly property color accentColor: dark ? "#75dfff" : "#285dcc"
    readonly property color primaryText: dark ? "#e8f5ff" : "#1f2937"
    readonly property color secondaryText: dark ? "#a6c5d9" : "#5f6f85"
    readonly property color selectedRowColor: dark ? "#193959" : "#eaf3ff"
    readonly property color hoverRowColor: dark ? "#19324a" : "#f1f5f9"

    implicitWidth: 600
    implicitHeight: itemCount === 0 ? 0
                                    : Math.min(itemCount, maxVisibleRows) * rowHeight + rowPadding * 2

    radius: 10
    color: dark ? "#102539" : "#ffffff"
    border.width: 1
    border.color: dark ? "#315e7b" : "#d7dfea"
    clip: true
    focus: false
    activeFocusOnTab: false

    function revealSelected() {
        if (selectedIndex >= 0 && selectedIndex < listView.count)
            listView.positionViewAtIndex(selectedIndex, ListView.Contain)
    }

    onSelectedIndexChanged: Qt.callLater(revealSelected)
    onEntriesChanged: Qt.callLater(revealSelected)
    ListView {
        id: listView
        anchors.fill: parent
        anchors.margins: root.rowPadding
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        focus: false
        activeFocusOnTab: false
        model: root.entries
        ScrollBar.vertical: ScrollBar {
            width: 5
            policy: ScrollBar.AsNeeded
            focusPolicy: Qt.NoFocus
        }
        delegate: Rectangle {
            id: row
            required property int index
            required property var modelData

            readonly property bool selected: root.selectedIndex === index
            readonly property bool hovered: pointer.containsMouse

            objectName: "slashItem_" + modelData.name
            width: listView.width
            height: root.rowHeight
            radius: 6
            color: selected ? root.selectedRowColor
                            : hovered ? root.hoverRowColor
                                      : "transparent"

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 13
                anchors.rightMargin: 16
                spacing: 12
                Text {
                    Layout.preferredWidth: 96
                    text: "/" + row.modelData.name
                    textFormat: Text.PlainText
                    color: row.selected ? root.accentColor : root.primaryText
                    font.family: "Consolas"
                    font.pixelSize: 14
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                }
                Text {
                    Layout.preferredWidth: 78
                    text: row.modelData.title
                    textFormat: Text.PlainText
                    color: root.primaryText
                    font.pixelSize: 14
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    text: row.modelData.hint
                    textFormat: Text.PlainText
                    color: root.secondaryText
                    font.pixelSize: 13
                    elide: Text.ElideRight
                }
                Text {
                    Layout.preferredWidth: 20
                    horizontalAlignment: Text.AlignHCenter
                    text: row.selected ? "↵" : ""
                    color: root.accentColor
                    font.pixelSize: 16
                }
            }
            MouseArea {
                id: pointer
                anchors.fill: parent
                hoverEnabled: true
                focus: false
                acceptedButtons: Qt.LeftButton
                cursorShape: Qt.PointingHandCursor
                onPositionChanged: if (containsMouse) root.selectedIndex = row.index
                onClicked: {
                    root.selectedIndex = row.index
                    root.chosen(row.index)
                }
                onWheel: function(wheel) { wheel.accepted = false }
            }
        }
    }
}
