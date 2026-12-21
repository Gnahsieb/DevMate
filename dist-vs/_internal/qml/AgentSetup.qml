import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Popup {
    id: box
    objectName: "agentSetup"
    required property var agent
    required property var models
    property string projectName
    property var folders: []
    property bool saved: false
    readonly property bool offline: !models.active
    readonly property bool valid: !!scan.ready && !agent.loading && testChoice.currentIndex >= 0 && !test.missing
    readonly property var scan: agent.scan
    readonly property var test: (scan.tests || [])[testChoice.currentIndex-1] || ({})
    readonly property bool automatic: testChoice.currentIndex === 0
    readonly property color blue: ManagerPalette.digital ? "#86c5ff" : "#285dce"
    readonly property color amber: ManagerPalette.digital ? "#ffbf78" : "#92520c"
    signal configured()
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(585, parent.width-44)
    padding: 23; modal: true; focus: true
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    background: Rectangle { radius: 16; color: ManagerPalette.surface; border.color: ManagerPalette.line }

    function configure() {
        let state = agent.preferences("scope")
        saved = state.saved
        folders = agent.scopes()
        scope.currentIndex = Math.max(0, folders.findIndex(function(item) { return item.path === state.scope }))
        retry.currentIndex = state.retries
        agent.inspect(folders[scope.currentIndex].path)
        open()
    }
    onClosed: agent.stopScan()
    component Caption: Text {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        color: ManagerPalette.ink; font.pixelSize: 13
        textFormat: Text.PlainText; elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component Tip: Caption {
        font.pixelSize: 12; color: ManagerPalette.softInk
        wrapMode: Text.Wrap; elide: Text.ElideNone
        lineHeight: 1.2
    }
    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            spacing: 9; Layout.fillWidth: true
            Text {
                text: "执行设置"
                color: ManagerPalette.ink; font.pixelSize: 19; font.weight: Font.DemiBold
            }
            Caption { text: box.projectName; color: ManagerPalette.muted }
        }
        Caption {
            visible: !box.offline
            text: box.models.model + "   ·   " + box.models.endpoint
            color: box.blue; font.pixelSize: 12
            ToolTip.visible: modelHot.hovered && truncated; ToolTip.text: text
            HoverHandler { id: modelHot }
        }
        RowLayout {
            visible: !!box.scan.recovery; Layout.fillWidth: true
            Caption { color: box.amber; text: "检测到未正常结束的修改，请检查源文件。" }
            ActionButton {
                objectName: "recoverAgent"; text: "查看上次改动"; implicitHeight: 31
                enabled: !box.agent.loading
                onClicked: box.agent.inspectRun(box.scan.recovery, false)
            }
        }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 6
            RowLayout {
                Layout.fillWidth: true
                Caption { text: "项目范围"; font.weight: Font.Medium }
                Text {
                    color: ManagerPalette.muted; font.pixelSize: 12
                    text: box.scan.busy ? "正在扫描…" : box.scan.ready ?
                          "可检索 " + box.scan.count + " 个文件" + (box.scan.partial ? "（已截取）" : "") : ""
                }
            }
            ToolChoice {
                id: scope; objectName: "agentScope"; Layout.fillWidth: true; implicitHeight: 35
                model: box.folders.map(function(row) {return row.title})
                popup.height: Math.min(218, popup.implicitHeight)
                onActivated: function(index) { box.agent.inspect(box.folders[index].path) }
            }
            Caption {
                color: box.scan.error ? ManagerPalette.danger : ManagerPalette.muted
                text: box.scan.error || box.scan.folder || "正在检查目录和测试入口…"
                elide: Text.ElideMiddle; font.pixelSize: 12
                ToolTip.visible: pathHot.hovered && truncated; ToolTip.text: text
                HoverHandler { id: pathHot }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 6
                RowLayout {
                    Layout.fillWidth: true
                    Caption { text: box.test.build ? "编译检查" : "自动测试"; font.weight: Font.Medium }
                    AbstractButton {
                        objectName: "agentPython"
                        visible: !!box.scan.python
                        text: "选择 Python"
                        implicitHeight: 18; implicitWidth: 84
                        ToolTip.visible: hovered && !!box.scan.pythonPath; ToolTip.text: box.scan.pythonPath || ""
                        contentItem: Text { text: parent.text; font.pixelSize: 12; color: box.blue; horizontalAlignment: Text.AlignRight }
                        onClicked: box.agent.choosePython()
                    }
                }
                ToolChoice {
                    id: testChoice; objectName: "agentTests"
                    enabled: !!box.scan.ready
                    model: box.scan.ready ? ["自动选择相关测试"].concat(box.scan.models || []) : []
                    Layout.fillWidth: true; Layout.minimumWidth: 0; implicitHeight: 35
                    popup.height: Math.min(200, popup.implicitHeight)
                    popup.y: -popup.height - 4
                    onModelChanged: currentIndex = count ? (box.scan.manual ? (box.scan.preset || 0)+1 : 0) : -1
                    ToolTip.visible: hovered && !!box.test.commands
                    ToolTip.text: box.test.commands || ""; ToolTip.delay: 350
                }
            }
            ColumnLayout {
                visible: !box.offline
                Layout.preferredWidth: 134; Layout.fillWidth: false; spacing: 6
                Caption { text: "失败后自动修复"; font.weight: Font.Medium }
                ToolChoice {
                    id: retry; objectName: "agentRetry"; Layout.fillWidth: true; implicitHeight: 35
                    model: ["不重试", "最多 1 次", "最多 2 次", "最多 3 次"]
                    enabled: box.automatic || (!!box.test.commands && !box.test.missing); currentIndex: 2
                    popup.y: -popup.height - 4
                }
            }
        }
        Tip {
            visible: !!box.scan.ready
            text: box.automatic ? "模型按任务选择验证方法。没有测试入口时，可检查 Python 或 JavaScript 语法。" :
                  box.test.missing ? "缺少 " + box.test.missing + "，请检查运行环境。" :
                  box.test.build ? "只检查能否编译，不执行单元测试。" :
                  box.test.generate ? "首次修改时一并新增并运行单元测试，不安装依赖。" :
                  box.test.commands || "保存后不自动测试，仍可使用 /test 手动验证。"
            maximumLineCount: 3; elide: Text.ElideRight
            ToolTip.visible: scopeHint.hovered && truncated; ToolTip.text: text
            HoverHandler { id: scopeHint }
        }
        Tip {
            visible: !!box.scan.changed; color: box.amber
            text: "之前的测试入口有变化，已重新检测可用命令。"
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: ManagerPalette.rule }
        Tip {
            text: "仅对本窗口的当前项目和模型生效。只读时不会运行测试。测试使用当前账户，请只运行可信项目。"
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8; Layout.topMargin: 3
            ActionButton {
                visible: box.saved
                objectName: "clearAccess"; text: "恢复默认"
                onClicked: { box.agent.revokeAccess(); box.configured(); box.close() }
            }
            Item { Layout.fillWidth: true }
            ActionButton { objectName: "cancelAgent"; text: "取消"; onClicked: box.close() }
            ActionButton {
                objectName: "startAgent"; text: "保存设置"; primary: true; enabled: box.valid
                onClicked: {
                    if (!box.agent.rememberAccess(testChoice.currentIndex-1, retry.currentIndex)) {
                        manager.feedback("error", "项目或模型已更改，请重新打开设置")
                        return
                    }
                    box.configured()
                    box.close()
                }
            }
        }
    }
}
