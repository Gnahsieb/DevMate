import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    default property alias rows: sidebarColumn.data
    implicitWidth: 238
    Layout.preferredWidth: 238
    Layout.fillHeight: true
    radius: 18
    color: ManagerPalette.surface
    border.color: ManagerPalette.line

    ColumnLayout {
        id: sidebarColumn
        anchors.fill: parent
        anchors.margins: 20
        spacing: 14
        RowLayout {
            spacing: 10
            Image {
                objectName: "managerLogo"
                source: "../../project-manager-icon.png"
                Layout.preferredWidth: 34; Layout.preferredHeight: 34
                Layout.maximumWidth: 34; Layout.maximumHeight: 34
                fillMode: Image.PreserveAspectFit
            }
            Text {
                text: "DevMate"
                color: ManagerPalette.ink
                font.pixelSize: 19; font.weight: Font.Bold
            }
        }
    }
}
