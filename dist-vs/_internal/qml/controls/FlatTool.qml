import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AbstractButton {
    id: action
    required property string symbols
    property string glyph: ""
    property string hint: text
    property color foreground: ManagerPalette.softInk
    property color hoverFill: ManagerPalette.hoverFill
    implicitHeight: 30
    implicitWidth: Math.max(30, iconLabel.implicitWidth + (text ? 18 : 0))
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.name: hint || text
    ToolTip.text: hint
    ToolTip.visible: !!hint && hovered && enabled
    ToolTip.delay: 460
    opacity: enabled ? 1 : 0.5
    contentItem: Item {
        Row {
            id: iconLabel
            anchors.centerIn: parent; spacing: 5
            Text {
                visible: !!action.glyph
                text: action.glyph; font.family: action.symbols; font.pixelSize: 14
                anchors.verticalCenter: parent.verticalCenter
                color: action.hovered ? ManagerPalette.ink : action.foreground
            }
            Text {
                visible: !!action.text
                text: action.text; textFormat: Text.PlainText
                font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter
                color: action.hovered ? ManagerPalette.ink : action.foreground
            }
        }
    }
    background: Rectangle {
        radius: 7
        color: action.hovered || action.visualFocus ? action.hoverFill : "transparent"
    }
    HoverHandler { cursorShape: action.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
}
