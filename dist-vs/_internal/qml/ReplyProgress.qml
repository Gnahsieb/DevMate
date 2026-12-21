import QtQuick
import QtQuick.Layouts

Item {
    id: root

    property string statusText: ""
    property int elapsedSeconds: 0
    property color ink: "#111111"
    property color muted: "#6B6B6B"
    property bool active: true

    implicitWidth: contentRow.implicitWidth
    implicitHeight: contentRow.implicitHeight

    Accessible.role: Accessible.Grouping
    Accessible.name: qsTr("回复进度")
    Accessible.description: stateText.text + qsTr("，已用 ") + timeText.text

    QtObject {
        id: internal

        function pad2(value) {
            return value < 10 ? "0" + value : "" + value
        }

        function formatElapsed(totalSeconds) {
            var total = Math.max(0, Math.floor(Number(totalSeconds) || 0))
            var hours = Math.floor(total / 3600)
            var minutes = Math.floor((total % 3600) / 60)
            var seconds = total % 60

            if (hours > 0)
                return hours + ":" + pad2(minutes) + ":" + pad2(seconds)

            return minutes + ":" + pad2(seconds)
        }

    }

    RowLayout {
        id: contentRow

        width: Math.min(root.width, implicitWidth)
        height: root.height
        layoutDirection: Qt.LeftToRight
        spacing: 8

        Rectangle {
            Layout.preferredWidth: 7
            Layout.preferredHeight: 7
            radius: width / 2
            color: root.ink
            SequentialAnimation on opacity {
                running: root.active && root.visible
                loops: Animation.Infinite
                NumberAnimation { from: 0.32; to: 1; duration: 760; easing.type: Easing.InOutSine }
                NumberAnimation { from: 1; to: 0.32; duration: 760; easing.type: Easing.InOutSine }
            }
        }

        Text {
            id: stateText
            objectName: "progressState"

            Layout.fillWidth: false
            Layout.minimumWidth: 0
            Layout.preferredWidth: stateText.implicitWidth
            Layout.alignment: Qt.AlignVCenter

            text: root.statusText || qsTr("正在回复")
            textFormat: Text.PlainText
            wrapMode: Text.NoWrap
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
            color: root.ink
            font.pixelSize: 13

            Accessible.role: Accessible.StaticText
            Accessible.name: text
            Accessible.description: qsTr("模型回复的当前状态")
        }

        Text {
            id: timeText
            objectName: "progressTime"

            Layout.fillWidth: false
            Layout.minimumWidth: timeText.implicitWidth
            Layout.preferredWidth: timeText.implicitWidth
            Layout.maximumWidth: timeText.implicitWidth
            Layout.alignment: Qt.AlignVCenter

            text: internal.formatElapsed(root.elapsedSeconds)
            textFormat: Text.PlainText
            wrapMode: Text.NoWrap
            elide: Text.ElideNone
            horizontalAlignment: Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
            color: root.muted
            font.pixelSize: 13

            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("已用时长 %1").arg(timeText.text)
            Accessible.description: qsTr("模型回复的已耗用时长")
        }
    }
}
