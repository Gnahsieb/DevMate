import QtQuick
import QtQuick.Layouts

Item {
    id: root

    property string message: ""
    property string fileName: ""
    property color ink: "#182033"
    property color muted: "#69707f"
    property color fill: "#f4f4f5"
    property color accent: "#555bea"

    implicitHeight: bubble.height
    height: implicitHeight

    TextMetrics {
        id: fileNameMetrics
        font.pixelSize: 12
        font.weight: Font.Normal
        text: root.fileName
    }

    Text {
        id: messageMetrics
        visible: false
        text: root.message
        textFormat: Text.PlainText
        font.pixelSize: 15
        font.weight: Font.Normal
        wrapMode: Text.NoWrap
    }

    Rectangle {
        id: bubble
        visible: root.fileName.length > 0 || root.message.length > 0
        anchors.top: parent.top
        anchors.right: parent.right
        width: visible
            ? Math.min(root.width * 0.82,
                       Math.ceil(Math.max(fileNameMetrics.advanceWidth,
                                          messageMetrics.implicitWidth)) + 30)
            : 0
        height: visible ? content.implicitHeight + 22 : 0
        radius: 16
        color: root.fill

        ColumnLayout {
            id: content
            x: 15
            y: 11
            width: Math.max(0, bubble.width - 30)
            height: implicitHeight
            spacing: 4

            Text {
                visible: root.fileName.length > 0
                Layout.minimumWidth: 0
                Layout.fillWidth: true
                text: root.fileName
                textFormat: Text.PlainText
                color: root.muted
                font.pixelSize: 12
                font.weight: Font.Normal
                wrapMode: Text.NoWrap
                maximumLineCount: 1
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignLeft
            }

            TextEdit {
                visible: root.message.length > 0
                Layout.minimumWidth: 0
                Layout.fillWidth: true
                text: root.message
                textFormat: TextEdit.PlainText
                color: root.ink
                font.pixelSize: 15
                font.weight: Font.Normal
                wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                readOnly: true
                selectByMouse: true
                selectionColor: root.accent
                selectedTextColor: "#ffffff"
            }
        }
    }
}
