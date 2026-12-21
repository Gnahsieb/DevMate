import QtQuick
import QtQuick.Controls

Button {
    id: compactBtn
    property string iconText: ""
    property string tipText: ""
    property bool busy: false
    property bool danger: false
    property bool success: false
    property string iconFont: iconText === "▶" || iconText === "■" ? "Segoe UI Symbol" : ""
    property url iconSource: ""
    implicitWidth: 34; implicitHeight: 34
    hoverEnabled: true
    Accessible.name: tipText
    opacity: enabled ? 1 : 0.55
    contentItem: Item {
        Image {
            anchors.centerIn: parent; width: 20; height: 20
            source: compactBtn.iconSource; fillMode: Image.PreserveAspectFit
            visible: !compactBtn.busy && compactBtn.iconSource.toString() !== ""
        }
        Text {
            anchors.fill: parent
            visible: compactBtn.busy || compactBtn.iconSource.toString() === ""
            text: compactBtn.busy ? "↻" : compactBtn.iconText
            color: compactBtn.danger ? ManagerPalette.danger : compactBtn.success ? ManagerPalette.success : ManagerPalette.accent
            font.pixelSize: 15; font.weight: Font.Bold; font.family: compactBtn.iconFont
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            RotationAnimation on rotation { running: compactBtn.busy && compactBtn.visible; loops: Animation.Infinite; from: 0; to: 360; duration: 900 }
        }
    }
    background: Rectangle {
        radius: 10
        color: compactBtn.hovered ? ManagerPalette.surface2 : ManagerPalette.surface
        border.width: 1
        border.color: compactBtn.danger && compactBtn.hovered ? ManagerPalette.danger
            : compactBtn.success && compactBtn.hovered ? ManagerPalette.success : ManagerPalette.line
    }
    ToolTip.visible: hovered
    ToolTip.delay: 450
    ToolTip.text: tipText
}
