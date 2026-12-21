import QtQuick
import QtQuick.Controls

CheckBox {
    id: toggle
    property color checkColor: ManagerPalette.accent
    property color checkText: ManagerPalette.accentText
    implicitHeight: 36
    implicitWidth: contentItem.implicitWidth + 38
    spacing: 7
    indicator: Rectangle {
        x: 0; anchors.verticalCenter: parent.verticalCenter
        width: 20; height: 20; radius: 6
        color: toggle.checked ? toggle.checkColor : (toggle.hovered ? ManagerPalette.surface2 : ManagerPalette.surface)
        border.width: toggle.checked ? 0 : 1.5
        border.color: toggle.hovered ? toggle.checkColor : ManagerPalette.fieldLine
        scale: toggle.down ? 0.88 : 1
        Behavior on color { ColorAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Text {
            anchors.centerIn: parent; text: "✓"; color: toggle.checkText
            font.pixelSize: 13; font.weight: Font.Bold
            opacity: toggle.checked ? 1 : 0; scale: toggle.checked ? 1 : 0.5
            Behavior on opacity { NumberAnimation { duration: 130 } }
            Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutBack } }
        }
    }
    contentItem: Text {
        leftPadding: toggle.indicator.width + toggle.spacing
        text: toggle.text; color: toggle.checked ? ManagerPalette.ink : ManagerPalette.muted
        font.pixelSize: 13; font.weight: Font.Medium
        verticalAlignment: Text.AlignVCenter
        Behavior on color { ColorAnimation { duration: 160 } }
    }
}
