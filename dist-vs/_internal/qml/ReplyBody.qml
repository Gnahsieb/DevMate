import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Column {
    id: body
    required property var dataModel
    required property var tasks
    required property string symbols
    required property string turnId
    required property string position
    property bool streaming: false
    property var done: []
    readonly property var parts: dataModel ? dataModel.parts || [] : []
    signal toggled(int step)
    spacing: 12

    component Selectable: TextEdit {
        color: ManagerPalette.ink
        font.pixelSize: 15; textFormat: TextEdit.RichText
        wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
        readOnly: true; selectByMouse: true; selectByKeyboard: true
        activeFocusOnTab: false
        selectionColor: ManagerPalette.accent; selectedTextColor: ManagerPalette.accentText
        palette.link: ManagerPalette.digital ? "#8ac8ff" : "#265da8"
        ToolTip.visible: !!hoveredLink
        ToolTip.text: hoveredLink
        ToolTip.delay: 450
        onLinkActivated: function(url) {
            if (/^https?:\/\/[^\s/]+/.test(url)) Qt.openUrlExternally(url)
        }
    }

    Repeater {
        // With an integer model, streaming a token does not recreate the entire response.
        model: body.parts.length
        delegate: Loader {
            id: piece
            required property int index
            width: body.width
            readonly property var part: body.parts[index] || ({})
            readonly property var kind: part.kind || ""
            sourceComponent: {
                switch (kind) {
                case "code": return code
                case "download": return download
                case "step": return step
                case "table": return table
                case "quote": return quote
                case "rule": return rule
                default: return prose
                }
            }
            Component {
                id: prose
                Selectable {
                    objectName: "prose" + body.position + "_" + piece.index
                    textFormat: piece.kind === "plain" ? TextEdit.PlainText : TextEdit.RichText
                    text: piece.part.html || piece.part.value || ""
                }
            }
            Component {
                id: rule
                Rectangle { implicitHeight: 1; color: ManagerPalette.rule }
            }
            Component {
                id: quote
                Item {
                    implicitHeight: comment.implicitHeight
                    Rectangle { width: 3; height: parent.height; radius: 1; color: ManagerPalette.rule }
                    Selectable {
                        id: comment
                        x: 15; width: parent.width - 15
                        color: ManagerPalette.softInk; text: piece.part.html || ""
                    }
                }
            }
            Component {
                id: step
                SoftCheck {
                    id: toggle
                    objectName: "chatStep" + body.position + "_" + piece.part.step
                    implicitHeight: Math.max(26, contentItem.implicitHeight + 2)
                    checked: body.done.indexOf(piece.part.step) >= 0
                    Accessible.name: piece.part.value || ""
                    onClicked: body.toggled(piece.part.step)
                    contentItem: Text {
                        textFormat: Text.PlainText
                        text: piece.part.value || ""
                        color: toggle.checked ? ManagerPalette.softInk : ManagerPalette.ink
                        leftPadding: 31; font.pixelSize: 15; font.strikeout: toggle.checked
                        verticalAlignment: Text.AlignVCenter; wrapMode: Text.Wrap
                    }
                }
            }
            Component {
                id: code
                ReplyCode {
                    part: piece.part; tasks: body.tasks; turnId: body.turnId
                    symbols: body.symbols; streaming: body.streaming
                    suffix: body.position + "_" + (piece.part.ordinal || 0)
                }
            }
            Component {
                id: download
                Rectangle {
                    implicitHeight: 54; radius: 12
                    color: ManagerPalette.rail; border.color: ManagerPalette.rule
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 15; anchors.rightMargin: 9; spacing: 10
                        Text { text: "\uE8A5"; font.family: body.symbols; color: ManagerPalette.ink; font.pixelSize: 18 }
                        Text {
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: piece.part.filename || ""
                            textFormat: Text.PlainText; elide: Text.ElideMiddle
                            color: ManagerPalette.ink; font.pixelSize: 14; font.weight: Font.Medium
                        }
                        FlatTool {
                            objectName: "saveAnswerFile" + body.position
                            glyph: "\uE896"; text: "保存"; symbols: body.symbols
                            onClicked: body.tasks.saveReplyFile(body.turnId, piece.part.ordinal)
                        }
                    }
                }
            }
            Component {
                id: table
                Column {
                    id: tableBody
                    readonly property var rows: piece.part.rows || []
                    readonly property int columns: rows.length ? Math.max(1,rows[0].length) : 1
                    property int limit: 28
                    spacing: 4
                    Flickable {
                        id: grid
                        objectName: "replyTable" + body.position + "_" + piece.index
                        width: parent.width
                        height: sheet.implicitHeight + (interactive ? 10 : 0)
                        boundsBehavior: Flickable.StopAtBounds; flickableDirection: Flickable.HorizontalFlick
                        contentWidth: sheet.width; contentHeight: height
                        interactive: contentWidth > width + 2; clip: true
                        ScrollBar.horizontal: ScrollBar { policy: grid.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                        Column {
                            id: sheet
                            width: Math.max(grid.width, 138 * tableBody.columns)
                            Repeater {
                                model: Math.min(tableBody.limit,tableBody.rows.length)
                                delegate: Column {
                                    id: tableRow
                                    required property int index
                                    readonly property var values: tableBody.rows[index] || []
                                    width: sheet.width
                                    Row {
                                        Repeater {
                                            model: tableRow.values
                                            delegate: Selectable {
                                                required property string modelData
                                                width: sheet.width / tableBody.columns
                                                font.pixelSize: 14
                                                font.weight: tableRow.index ? Font.Normal : Font.DemiBold
                                                text: modelData
                                                topPadding: 10; bottomPadding: 10
                                                leftPadding: 5; rightPadding: 15
                                            }
                                        }
                                    }
                                    Rectangle { width: parent.width; height: 1; color: ManagerPalette.rule }
                                }
                            }
                        }
                    }
                    FlatTool {
                        visible: tableBody.rows.length > tableBody.limit
                        text: "显示更多行"
                        symbols: body.symbols; glyph: "\uE70D"
                        onClicked: tableBody.limit += 28
                    }
                }
            }
        }
    }
    Rectangle {
        id: downloads
        visible: !body.streaming && !!body.dataModel && body.dataModel.count > 1
        objectName: "fileBundle" + body.position
        width: parent.width; height: 54; radius: 12
        color: ManagerPalette.surface; border.color: ManagerPalette.rule
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 9; spacing: 11
            Text { text: "\uE8B7"; font.family: body.symbols; color: ManagerPalette.ink; font.pixelSize: 18 }
            Text {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: (body.dataModel ? body.dataModel.count || 0 : 0) + " 个文件"
                color: ManagerPalette.ink; font.pixelSize: 14; font.weight: Font.Medium
            }
            FlatTool {
                objectName: "saveBundle" + body.position
                glyph: "\uE896"; text: "打包下载 ZIP"; symbols: body.symbols
                onClicked: body.tasks.saveReplyFile(body.turnId, -1)
            }
        }
    }
}
