import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: strip
    property string message: manager.status
    property int reservedRight: 14
    Layout.fillWidth: true
    implicitHeight: 45
    radius: 10
    color: ManagerPalette.surface2
    Text {
        anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: strip.reservedRight
        verticalAlignment: Text.AlignVCenter
        text: strip.message; color: ManagerPalette.muted
        textFormat: Text.PlainText
        elide: Text.ElideRight
    }
}
