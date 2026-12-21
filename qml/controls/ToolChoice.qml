import QtQuick
import QtQuick.Controls

ComboBox {
    id: choice
    implicitHeight: 38
    font.pixelSize: 13
    contentItem: Text {
        leftPadding: 12; rightPadding: 28
        text: choice.displayText; textFormat: Text.PlainText; color: ManagerPalette.ink
        font: choice.font; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }
    indicator: Item {
        x: choice.width - width - 13; anchors.verticalCenter: parent.verticalCenter
        width: 14; height: 14
        rotation: choice.popup.visible ? 180 : 0
        scale: choice.hovered ? 1.18 : 1
        Behavior on rotation { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }
        Behavior on scale { NumberAnimation { duration: 240; easing.type: Easing.OutBack } }
        Canvas {
            id: arrowCanvas
            anchors.fill: parent
            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                ctx.strokeStyle = ManagerPalette.accent
                ctx.lineWidth = 1.8
                ctx.lineCap = "round"
                ctx.lineJoin = "round"
                ctx.beginPath()
                ctx.moveTo(2.5, 5)
                ctx.lineTo(7, 9.5)
                ctx.lineTo(11.5, 5)
                ctx.stroke()
            }
            Connections { target: ManagerPalette; function onAccentChanged() { arrowCanvas.requestPaint() } }
        }
    }
    background: Rectangle {
        radius: 10; color: choice.hovered || choice.popup.visible ? ManagerPalette.surface2 : ManagerPalette.surface
        border.width: 1; border.color: choice.activeFocus || choice.popup.visible ? ManagerPalette.accent : ManagerPalette.line
        scale: choice.hovered ? 1.015 : 1
        Behavior on color { ColorAnimation { duration: 150 } }
        Behavior on border.color { ColorAnimation { duration: 150 } }
        Behavior on scale { NumberAnimation { duration: 280; easing.type: Easing.OutBack } }
    }
    delegate: ItemDelegate {
        id: option
        required property var modelData
        required property int index
        width: choice.width; height: 36
        hoverEnabled: true
        scale: hovered ? 1.035 : 1
        Behavior on scale { NumberAnimation { duration: 300; easing.type: Easing.OutBack } }
        contentItem: Text {
            text: modelData; color: option.hovered ? ManagerPalette.accent : ManagerPalette.ink; font.pixelSize: 13
            leftPadding: 12; verticalAlignment: Text.AlignVCenter
            Behavior on color { ColorAnimation { duration: 140 } }
        }
        background: Rectangle {
            radius: 7
            color: option.hovered || option.highlighted || choice.currentIndex === index ? ManagerPalette.surface2 : ManagerPalette.surface
            Behavior on color { ColorAnimation { duration: 120 } }
        }
    }
    popup: Popup {
        y: choice.height + 5; width: choice.width
        implicitHeight: contentItem.implicitHeight + 8
        padding: 4
        background: Rectangle { radius: 11; color: ManagerPalette.surface; border.width: 1; border.color: ManagerPalette.line }
        contentItem: ListView {
            implicitHeight: contentHeight
            model: choice.popup.visible ? choice.delegateModel : null
            currentIndex: choice.highlightedIndex
            clip: true
        }
    }
}
