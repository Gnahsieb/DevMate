import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Popup {
    id: box
    objectName: "agentReport"
    required property var tasks
    required property string symbols
    readonly property var agent: tasks.agent
    readonly property var data: agent.report
    readonly property bool review: agent.reviewing
    readonly property var files: data.files || []
    readonly property var tests: data.tests || []
    readonly property bool dark: ManagerPalette.digital
    readonly property color blue: dark ? "#88baff" : "#285ec8"
    readonly property color green: dark ? "#72e4b8" : "#087154"
    property int page: 0
    property int selected: 0
    readonly property var file: files[selected] || ({})
    readonly property string logText: tests.map(function(test) {
        const code = test.exitCode === null ? "执行中断" : "退出码 " + test.exitCode
        const phase = test.baseline ? "改动前对照" : test.round === 0 ? "独立验证" :
                      test.round === 1 ? "首次验证" : "第 " + test.round + " 轮验证"
        return [phase + "  ·  " + test.command, (test.passed ? "通过" : "未通过") + "  ·  " + code +
                "  ·  " + test.seconds + " 秒" + (test.preexisting ? "  ·  与改动前相同" : ""), test.problem, test.log].filter(Boolean).join("\n")
    }).join("\n\n──────────────────────────────────────\n\n")
    parent: Overlay.overlay; anchors.centerIn: parent
    width: Math.min(904, parent.width - 64)
    height: Math.min(700, parent.height - 58)
    padding: 22; modal: true; focus: true
    closePolicy: review || agent.loading ? Popup.NoAutoClose : Popup.CloseOnEscape
    background: Rectangle { color: ManagerPalette.surface; radius: 17; border.color: ManagerPalette.line }

    Connections {
        target: box.agent
        function onShowReport(logs) {
            box.page = logs && box.tests.length ? 1 : box.files.length ? 0 : box.tests.length ? 1 : 2
            box.selected = 0
            box.open()
            list.positionViewAtBeginning()
            viewport.contentY = 0
        }
        function onHideReview() { box.close() }
    }
    component Caption: Text {
        color: ManagerPalette.ink; font.pixelSize: 13; textFormat: Text.PlainText
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Tab: AbstractButton {
        id: tab
        required property int number
        implicitHeight: 34; implicitWidth: contentItem.implicitWidth + 24
        hoverEnabled: true
        contentItem: Caption {
            text: tab.text; horizontalAlignment: Text.AlignHCenter
            font.weight: box.page === tab.number ? Font.DemiBold : Font.Normal
            color: box.page === tab.number ? ManagerPalette.ink : ManagerPalette.muted
        }
        background: Rectangle {
            radius: 8
            color: box.page === tab.number ? ManagerPalette.surface2 : tab.hovered ? ManagerPalette.hoverFill : "transparent"
        }
        onClicked: { box.page = number; viewport.contentY = 0 }
    }
    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Caption {
                objectName: "agentReportTitle"
                text: box.review ? "确认这轮修改" : box.data.status || "执行记录"
                font.pixelSize: 18; font.weight: Font.DemiBold
                Layout.maximumWidth: box.width * 0.64
            }
            Caption {
                Layout.fillWidth: true; Layout.minimumWidth: 0
                text: (box.data.project ? box.data.project + "  ·  " : "") +
                      (box.data.scope === "." ? "项目根目录" : box.data.scope || "")
                color: ManagerPalette.muted
            }
            Caption { text: "+" + (box.data.added || 0); visible: box.files.length > 0; color: box.green }
            Caption { text: "−" + (box.data.removed || 0); visible: box.files.length > 0; color: ManagerPalette.danger }
        }
        Caption {
            visible: !!text; text: box.data.label || ""
            Layout.fillWidth: true; Layout.minimumWidth: 0
            maximumLineCount: 2; wrapMode: Text.Wrap; color: ManagerPalette.muted
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 3
            Tab { objectName: "agentFilesTab"; number: 0; text: "文件变更  " + box.files.length; visible: !!box.files.length }
            Tab { objectName: "agentTestsTab"; number: 1; text: "测试日志  " + box.tests.length; visible: !!box.tests.length }
            Tab { objectName: "agentEventsTab"; number: 2; text: "执行过程" }
            Item { Layout.fillWidth: true }
            FlatTool {
                objectName: "copyAgentView"; visible: box.page !== 2; symbols: box.symbols
                glyph: "\uE8C8"; text: box.page === 0 ? "复制差异" : "复制日志"
                onClicked: if (box.tasks.copyCode(source.text)) manager.feedback("success", "已复制")
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 120
            border.color: ManagerPalette.line; radius: 10; color: ManagerPalette.surface
            RowLayout {
                anchors.fill: parent; anchors.margins: 6; spacing: 7
                ListView {
                    id: list
                    visible: box.page === 0
                    Layout.preferredWidth: Math.min(244, box.width * .27)
                    Layout.fillHeight: true; boundsBehavior: Flickable.StopAtBounds
                    clip: true; model: box.files; spacing: 3
                    ScrollBar.vertical: ScrollBar { width: 5 }
                    delegate: AbstractButton {
                        id: entry
                        required property int index
                        required property var modelData
                        objectName: "agentFile" + index
                        width: ListView.view.width; height: 49; hoverEnabled: true
                        Accessible.name: modelData.path
                        ToolTip.visible: hovered; ToolTip.text: modelData.path; ToolTip.delay: 480
                        background: Rectangle {
                            radius: 7
                            color: entry.index === box.selected ? ManagerPalette.surface2 : entry.hovered ? ManagerPalette.hoverFill : "transparent"
                        }
                        contentItem: ColumnLayout {
                            spacing: 3
                            Caption {
                                Layout.fillWidth: true; Layout.leftMargin: 8; Layout.rightMargin: 7
                                text: entry.modelData.path; elide: Text.ElideMiddle
                                font.weight: entry.index === box.selected ? Font.DemiBold : Font.Normal
                            }
                            RowLayout {
                                spacing: 6; Layout.leftMargin: 8
                                Caption { text: entry.modelData.created ? "新增" : "修改"; color: ManagerPalette.muted; font.pixelSize: 11 }
                                Caption { text: "+" + entry.modelData.added; color: box.green; font.pixelSize: 11 }
                                Caption { text: "−" + entry.modelData.removed; color: ManagerPalette.danger; font.pixelSize: 11 }
                            }
                        }
                        onClicked: { box.selected = entry.index; viewport.contentY = 0 }
                    }
                }
                Rectangle { visible: list.visible; implicitWidth: 1; Layout.fillHeight: true; color: ManagerPalette.line }
                Flickable {
                    id: viewport; objectName: "agentViewport"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    Layout.minimumWidth: 0; clip: true; boundsBehavior: Flickable.StopAtBounds
                    contentWidth: width; contentHeight: Math.max(height, (box.page === 2 ? trail.height : source.height) + 16)
                    ScrollBar.vertical: ScrollBar { width: 7 }
                    AgentSteps {
                        id: trail; visible: box.page === 2
                        x: 12; y: 7; width: parent.width - 28
                        entries: box.data.events || []; dark: box.dark; ink: ManagerPalette.ink; muted: ManagerPalette.muted
                    }
                    TextEdit {
                        id: source; objectName: "agentReportText"
                        x: 10; y: 8; width: Math.max(60, viewport.width - 26)
                        visible: box.page !== 2
                        text: box.page === 0 ? (box.file.diff || "") : box.page === 1 ? box.logText : ""
                        readOnly: true; textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.WrapAnywhere; color: ManagerPalette.ink
                        font.family: "Consolas, Microsoft YaHei UI"; font.pixelSize: 13
                        selectByMouse: true; selectByKeyboard: true
                        selectionColor: box.blue; selectedTextColor: ManagerPalette.surface
                        property string language: box.page === 0 ? "diff" : "text"
                        function format() { box.tasks.colourCode(textDocument, language, box.dark) }
                        Component.onCompleted: format()
                        onLanguageChanged: Qt.callLater(format)
                        Connections { target: box; function onDarkChanged() { source.format() } }
                    }
                }
            }
        }
        RowLayout {
            spacing: 10; Layout.fillWidth: true
            ActionButton {
                objectName: "undoAgent"; visible: !box.review && !!box.data.canUndo
                enabled: !box.tasks.busy && !box.agent.loading; danger: true; text: "撤回本次修改"
                onClicked: confirmUndo.open()
            }
            Caption {
                Layout.fillWidth: true; Layout.minimumWidth: 0; color: ManagerPalette.muted; font.pixelSize: 12
                text: box.review ? "确认后写入所选项目，并按约定验证。" :
                      box.data.state === "reverted" || box.data.state === "undone" ? "这里显示的是撤回前的差异。" :
                      box.data.canUndo ? "检测到后续编辑时会停止撤回。" : "仅保存在本机"
            }
            ActionButton {
                objectName: "declineEdits"; visible: box.review; text: "停止任务"
                onClicked: { box.agent.decide(false); box.close() }
            }
            ActionButton {
                visible: !!box.data.recovery; objectName: "keepAgent"
                text: "保留现状"; enabled: !box.agent.loading
                onClicked: { box.agent.keepChanges(); if (!box.data.recovery) box.close() }
            }
            ActionButton {
                objectName: "acceptEdits"; visible: box.review; primary: true; text: "应用修改"
                onClicked: { box.agent.decide(true); box.close() }
            }
            ActionButton {
                objectName: "closeAgentReport"; visible: !box.review
                text: "完成"; primary: true; enabled: !box.agent.loading
                onClicked: box.close()
            }
        }
    }
    Popup {
        id: confirmUndo
        parent: Overlay.overlay; anchors.centerIn: parent; modal: true; focus: true
        width: 428; padding: 22; closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: ManagerPalette.surface; border.color: ManagerPalette.line; radius: 15 }
        contentItem: ColumnLayout {
            spacing: 14
            Caption { text: "撤回这次修改？"; font.pixelSize: 17; font.weight: Font.DemiBold }
            Caption {
                Layout.fillWidth: true; wrapMode: Text.Wrap; elide: Text.ElideNone
                text: "将恢复之前的源码，并移除本次新建的文件。测试脚本产生的其他文件不会随之撤回。"
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: confirmUndo.close() }
                ActionButton {
                    objectName: "confirmUndoAgent"; text: "确认撤回"; danger: true
                    onClicked: { confirmUndo.close(); box.agent.undo() }
                }
            }
        }
    }
}
