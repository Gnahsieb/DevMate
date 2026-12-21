import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Rectangle {
    id: panel
    required property var part
    required property var tasks
    required property string turnId
    required property string suffix
    required property string symbols
    required property bool streaming
    readonly property bool dark: ManagerPalette.digital
    readonly property bool document: !!part.named && /\.(docx|xlsx|pdf|md|txt|csv|tsv)$/i.test(part.filename || "")
    readonly property string extension: (part.filename || "").split(".").pop().toLowerCase()
    readonly property string fileType: ({docx:"Word 文档", xlsx:"Excel 工作簿", pdf:"PDF 文档",
                                        md:"Markdown 文档", txt:"文本文档", csv:"CSV 表格", tsv:"TSV 表格"})[extension] || extension.toUpperCase()
    readonly property bool ready: !streaming && !!part.closed && part.ordinal < 64
    readonly property bool longSource: sourceText.contentHeight > 454
    property bool collapsed: document && !streaming
    property bool expanded: false
    objectName: "codePanel" + suffix
    implicitHeight: content.implicitHeight + 2
    color: dark ? ManagerPalette.bg : "#f7f7f8"
    border.color: ManagerPalette.rule
    radius: 13

    Column {
        id: content
        x: 1; y: 1; width: parent.width - 2
        Item {
            width: parent.width
            height: panel.document ? 59 : 43
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14; anchors.rightMargin: 8
                spacing: 4
                Text {
                    visible: panel.document
                    text: "\uE8A5"; font.family: panel.symbols; font.pixelSize: 21
                    color: ManagerPalette.ink
                    Layout.rightMargin: 6
                }
                Column {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0; spacing: 3
                    RowLayout {
                        width: parent.width; spacing: 9
                        Text {
                            objectName: "codeTitle" + panel.suffix
                            Layout.minimumWidth: 0; Layout.maximumWidth: parent.width
                            text: panel.part.named ? panel.part.filename : panel.part.language || "text"
                            color: ManagerPalette.ink; font.pixelSize: panel.document ? 14 : 13
                            font.weight: Font.DemiBold; textFormat: Text.PlainText; elide: Text.ElideMiddle
                            ToolTip.visible: titleHover.hovered && truncated
                            ToolTip.text: text
                            HoverHandler { id: titleHover }
                        }
                        Text {
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: !panel.document && panel.part.named ? panel.part.language || "" : ""
                            color: ManagerPalette.softInk; font.pixelSize: 12
                            textFormat: Text.PlainText; elide: Text.ElideRight
                        }
                    }
                    Text {
                        visible: panel.document
                        width: parent.width
                        text: panel.fileType +
                              (panel.streaming ? "  ·  正在生成" : !panel.part.closed ? "  ·  文件内容不完整" :
                               "  ·  " + panel.part.lines + " 行")
                        font.pixelSize: 12; color: ManagerPalette.softInk
                        textFormat: Text.PlainText; elide: Text.ElideRight
                    }
                }
                FlatTool {
                    id: copySource
                    objectName: "copyCode" + panel.suffix
                    symbols: panel.symbols
                    glyph: copied.running ? "\uE73E" : "\uE8C8"
                    text: copied.running ? "已复制" : "复制"
                    hint: panel.document ? "复制文件原文" : "复制完整代码"
                    enabled: !!panel.part.value
                    onClicked: if (panel.tasks.copyCode(panel.part.value)) copied.restart()
                    Timer { id: copied; interval: 1600 }
                }
                FlatTool {
                    objectName: "saveCode" + panel.suffix
                    symbols: panel.symbols
                    glyph: "\uE896"; text: "保存"
                    enabled: panel.ready
                    hint: panel.streaming ? "回复完成后可保存" : !panel.part.closed ? "内容未完整结束，请让模型补全" :
                          "另存为 " + (panel.part.filename || "")
                    onClicked: panel.tasks.saveReplyFile(panel.turnId, panel.part.ordinal)
                }
                FlatTool {
                    objectName: "collapseCode" + panel.suffix
                    symbols: panel.symbols
                    glyph: panel.collapsed ? "\uE70D" : "\uE70E"
                    hint: panel.collapsed ? (panel.document ? "预览文件原文" : "展开代码") : "收起"
                    onClicked: panel.collapsed = !panel.collapsed
                }
            }
        }
        Rectangle {
            visible: !panel.collapsed
            width: parent.width; height: 1; color: ManagerPalette.rule
        }
        Flickable {
            id: viewport
            objectName: "codeViewport" + panel.suffix
            visible: !panel.collapsed
            width: parent.width - 30; x: 15
            height: Math.ceil(Math.max(20, panel.expanded || panel.streaming ? sourceText.contentHeight :
                                Math.min(454, sourceText.contentHeight))) + 24 + (contentWidth > width ? 9 : 0)
            contentWidth: Math.max(width, sourceText.contentWidth + 2)
            contentHeight: height
            boundsBehavior: Flickable.StopAtBounds; flickableDirection: Flickable.HorizontalFlick
            interactive: contentWidth > width
            clip: true
            ScrollBar.horizontal: ScrollBar { policy: viewport.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
            TextEdit {
                id: sourceText
                objectName: "sourceText" + panel.suffix
                y: 12
                width: Math.max(10, viewport.width)
                text: (panel.part.value || "").replace(/\r?\n$/, "")
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.NoWrap
                readOnly: true
                selectByKeyboard: true; selectByMouse: true; activeFocusOnTab: false
                selectionColor: ManagerPalette.accent; selectedTextColor: ManagerPalette.accentText
                color: ManagerPalette.ink
                font.family: "Consolas"; font.pixelSize: 15
                readonly property string language: panel.part.language || ""
                property bool initialized: false
                function format() {
                    if (initialized) panel.tasks.colourCode(textDocument, language, panel.dark)
                }
                Component.onCompleted: { initialized = true; format() }
                onLanguageChanged: format()
                Connections { target: panel; function onDarkChanged() { sourceText.format() } }
            }
        }
        Item {
            visible: !panel.collapsed && panel.longSource && !panel.streaming
            width: parent.width; height: 40
            Rectangle { width: parent.width; height: 1; color: ManagerPalette.rule }
            FlatTool {
                objectName: "expandCode" + panel.suffix
                anchors.centerIn: parent
                symbols: panel.symbols
                glyph: panel.expanded ? "\uE70E" : "\uE70D"
                text: panel.expanded ? "只显示前几行" : "展开全部 " + panel.part.lines + " 行"
                onClicked: panel.expanded = !panel.expanded
            }
        }
        Text {
            visible: !panel.streaming && !panel.part.closed
            width: parent.width; leftPadding: 15; rightPadding: 15; bottomPadding: 10
            color: ManagerPalette.softInk; font.pixelSize: 12; wrapMode: Text.Wrap
            text: "代码块没有结束标记，请先让模型补全，再保存文件。"
        }
    }
}
