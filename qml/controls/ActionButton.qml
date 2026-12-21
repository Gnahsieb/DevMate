import QtQuick
import QtQuick.Controls

Button {
    id: btn
    property bool primary: false
    property bool danger: false
    property bool busy: false
    property string iconText: ""
    property url iconSource: ""
    property color iconColor: ManagerPalette.accent
    property color primaryColor: ManagerPalette.accent
    property color primaryText: ManagerPalette.accentText
    opacity: enabled ? 1 : 0.55
    implicitHeight: 38
    implicitWidth: Math.max(94, contentItem.implicitWidth + 28)
    font.pixelSize: 13; font.weight: Font.DemiBold
    contentItem: Item {
        implicitWidth: buttonRow.implicitWidth; implicitHeight: buttonRow.implicitHeight
        Row {
            id: buttonRow; anchors.centerIn: parent; spacing: 7
            Image {
                visible: !btn.busy && btn.iconSource.toString() !== ""
                source: btn.iconSource; width: 18; height: 18
                fillMode: Image.PreserveAspectFit
            }
            Text {
                width: (btn.busy || btn.iconText !== "") ? 15 : 0; height: 18; visible: btn.busy || btn.iconText !== ""
                text: btn.iconText !== "" ? btn.iconText : "↻"
                color: btn.primary ? btn.primaryText : btn.iconColor
                font.pixelSize: 14; font.weight: Font.Bold
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                RotationAnimation on rotation { running: btn.busy && btn.iconText === "" && btn.visible; loops: Animation.Infinite; from: 0; to: 360; duration: 900 }
            }
            Text {
                text: btn.text; textFormat: Text.PlainText; color: btn.primary ? btn.primaryText : btn.danger ? ManagerPalette.danger : ManagerPalette.ink
                font: btn.font; height: 18; verticalAlignment: Text.AlignVCenter
            }
        }
    }
    background: Rectangle {
        radius: 11
        color: btn.primary ? (btn.hovered ? Qt.lighter(btn.primaryColor, 1.1) : btn.primaryColor) : btn.hovered ? ManagerPalette.surface2 : ManagerPalette.surface
        border.width: btn.primary ? 0 : 1
        border.color: btn.danger && btn.hovered ? ManagerPalette.danger : ManagerPalette.line
        Behavior on color { ColorAnimation { duration: 130 } }
    }
}
