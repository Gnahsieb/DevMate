import QtQuick
import QtQuick.Controls

AbstractButton {
    id: entry
    property bool selected: false
    implicitHeight: 48
    leftPadding: 14
    rightPadding: 14
    hoverEnabled: true
    contentItem: Text {
        text: entry.text
        textFormat: Text.PlainText
        color: ManagerPalette.ink
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: 14
    }
    background: Rectangle {
        radius: 12
        color: entry.selected || entry.hovered ? ManagerPalette.surface2 : "transparent"
        border.width: entry.selected || entry.visualFocus ? 1 : 0
        border.color: ManagerPalette.accent
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }
}
