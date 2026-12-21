import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Item {
    id: view
    objectName: "conversationView"
    required property var tasks
    required property var turns
    required property string symbols
    required property color ink
    required property color muted
    required property color fill
    required property color accent
    property var outgoing: ({})
    property bool running: false
    readonly property bool progressOffscreen: running && scroll.contentY + scroll.height < scroll.contentHeight - 18
    property string failure: ""
    property int limit: 32
    readonly property int first: Math.max(0, turns.length-limit)
    signal progressChanged(string id, int step)
    signal reused(var row)
    signal contextRequested(real x, real y, var message)

    // Keep native text selection, code controls and wheel scrolling on their usual buttons.
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: function(eventPoint) {
            const point = eventPoint.scenePosition
            let message = {}
            let node = stack
            while (node) {
                const name = node.objectName || ""
                if (name.startsWith("exchange") && node.modelData)
                    message.id = node.modelData.id
                if (name.startsWith("userMessage")) {
                    message.kind = "prompt"
                    message.text = node.message || node.fileName
                } else if (name.startsWith("assistantMessage") || name.startsWith("rawMessage")) {
                    message.kind = "reply"
                } else if (name.startsWith("codePanel") && node.part) {
                    message.kind = "code"
                    message.text = node.part.value
                    message.ordinal = node.part.ordinal
                    message.ready = node.ready
                }
                if (typeof node.selectedText === "string" && node.selectedText.length)
                    message.selection = node.selectedText
                const local = node.mapFromItem(null, point.x, point.y)
                node = node.childAt(local.x,local.y)
            }
            if (view.running && !message.id) return
            view.contextRequested(point.x, point.y, message)
        }
    }

    function latest() {
        scroll.follow = true
        Qt.callLater(scroll.toEnd)
    }
    function openConversation() {
        limit = 32
        latest()
    }
    onVisibleChanged: if (visible) latest()

    component LabelText: Text {
        font.pixelSize: 13
        color: view.muted
        textFormat: Text.PlainText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component IconAction: FlatTool {
        symbols: view.symbols
        implicitWidth: 29; implicitHeight: 29
    }
    function duration(ms) {
        if (!(ms >= 0)) return ""
        if (ms < 1000) return "用时不到 1 秒"
        let sec = Math.floor(ms / 1000)
        return "用时 " + (sec >= 60 ? Math.floor(sec / 60) + " 分 " : "") + sec % 60 + " 秒"
    }
    component Message: ChatPrompt {
        width: stack.width
        fill: view.fill; ink: view.ink; muted: view.muted; accent: view.accent
    }
    component Answer: TextEdit {
        width: parent.width
        font.pixelSize: 15
        color: view.ink
        wrapMode: TextEdit.Wrap
        textFormat: TextEdit.PlainText
        readOnly: true
        selectByMouse: true
        selectByKeyboard: true
        selectionColor: view.accent
        selectedTextColor: ManagerPalette.accentText
        activeFocusOnTab: false
    }

    Flickable {
        id: scroll; objectName: "chatScroll"
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: width
        contentHeight: stack.implicitHeight + 22
        flickableDirection: Flickable.VerticalFlick
        property bool follow: true
        function toEnd() {
            if (follow && visible && !moving && !bar.pressed)
                contentY = Math.max(0, contentHeight-height)
        }
        onContentYChanged: if (moving || bar.pressed) follow = contentY >= contentHeight-height-16
        onMovementEnded: follow = contentY >= contentHeight-height-16
        onHeightChanged: Qt.callLater(toEnd)
        onContentHeightChanged: Qt.callLater(toEnd)
        ScrollBar.vertical: ScrollBar { id: bar }
        Column {
            id: stack
            width: Math.max(1, scroll.width-32)
            x: 16; y: 10; spacing: 22
            ActionButton {
                objectName: "olderMessages"
                visible: view.first > 0
                anchors.horizontalCenter: parent.horizontalCenter
                text: "查看更早的消息"
                onClicked: {
                    let oldHeight = scroll.contentHeight
                    let oldY = scroll.contentY
                    scroll.follow = false
                    view.limit += 32
                    Qt.callLater(function() { scroll.contentY = Math.max(0,oldY+scroll.contentHeight-oldHeight) })
                }
            }
            Repeater {
                model: view.turns.slice(view.first)
                delegate: Column {
                    id: exchange
                    required property var modelData
                    required property int index
                    readonly property int position: view.first + index
                    objectName: "exchange" + position
                    width: stack.width
                    spacing: 20
                    property bool raw: false
                    property bool undoing: false
                    Message {
                        objectName: "userMessage" + exchange.position
                        message: modelData.skill ? "/" + modelData.skill +
                            (modelData.prompt && modelData.skill !== "test" ? " " + modelData.prompt : "") :
                            modelData.prompt || (modelData.file ? "" :
                            ({inspect:"检查项目", guide:"起草项目协作说明"})[modelData.mode] || modelData.title)
                        fileName: [modelData.agentScope, modelData.file].filter(Boolean).join("、")
                    }
                    Column {
                        width: parent.width; spacing: 10
                        LabelText {
                            visible: modelData.contextTurns !== undefined && modelData.contextTurns < exchange.position
                            text: "本轮已引用最近 " + (modelData.contextTurns || 0) + " 轮，较早消息超出上下文容量"
                            width: parent.width; font.pixelSize: 12
                        }
                        LabelText {
                            visible: /已撤回|已恢复原文件/.test(exchange.modelData.agentStatus || "")
                            width: parent.width; font.pixelSize: 13
                            text: "本轮修改已撤回。下方是当时的回复和测试记录。"
                        }
                        RunTrace {
                            objectName: "executionTrace" + exchange.position
                            width: parent.width
                            visible: !!exchange.modelData.agentRun && stepCount > 0
                            agent: view.tasks.agent
                            stepCount: exchange.modelData.agentStepCount || 0
                            runKey: exchange.modelData.agentRun || ""
                            dark: ManagerPalette.digital
                            onExpandedChanged: if (expanded) scroll.follow = false
                        }
                        GoalReview {
                            objectName: "acceptance" + exchange.position
                            width: parent.width
                            entries: exchange.modelData.agentChecks || []
                            caption: exchange.modelData.agentOutcome === "undone" ? "撤回前的验收" : "验收结果"
                            dark: ManagerPalette.digital
                            onExpandedChanged: if (expanded) scroll.follow = false
                        }
                        ReplyBody {
                            objectName: "assistantMessage" + exchange.position
                            width: parent.width
                            visible: !exchange.raw
                            tasks: view.tasks; dataModel: exchange.modelData.body
                            symbols: view.symbols; position: String(exchange.position)
                            turnId: exchange.modelData.id; done: exchange.modelData.done
                            onToggled: function(step) { view.progressChanged(exchange.modelData.id, step) }
                        }
                        Answer {
                            objectName: "rawMessage" + exchange.position
                            visible: exchange.raw
                            text: exchange.raw ? modelData.answer : ""
                        }
                        RowLayout {
                            visible: !!exchange.modelData.agentRun
                            width: parent.width; spacing: 6
                            Rectangle {
                                implicitWidth: 7; implicitHeight: 7; radius: 4
                                readonly property string stateText: exchange.modelData.agentStatus || ""
                                color: stateText.includes("冲突") || stateText.includes("未完成") || stateText.includes("未通过") ?
                                       ManagerPalette.danger : stateText.includes("通过") ? ManagerPalette.success :
                                       stateText.includes("未运行") ? "#d29433" : view.muted
                            }
                            LabelText {
                                objectName: "agentStatus" + exchange.position
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: exchange.undoing ? "撤回本轮修改？" : exchange.modelData.agentStatus || ""
                                color: view.ink; font.pixelSize: 13
                                ToolTip.visible: statusHover.hovered && truncated; ToolTip.text: text
                                HoverHandler { id: statusHover }
                            }
                            LabelText {
                                visible: !!exchange.modelData.agentAdded && !exchange.undoing && parent.width > 490
                                text: "+" + (exchange.modelData.agentAdded || 0)
                                color: ManagerPalette.success; font.pixelSize: 12
                            }
                            LabelText {
                                visible: !!exchange.modelData.agentRemoved && !exchange.undoing && parent.width > 490
                                text: "−" + (exchange.modelData.agentRemoved || 0)
                                color: ManagerPalette.danger; font.pixelSize: 12
                            }
                            FlatTool {
                                objectName: "undoInChat" + exchange.position
                                symbols: view.symbols; glyph: "\uE7A7"
                                text: exchange.undoing ? "确认撤回" : ""
                                hint: "撤回本轮文件修改"
                                visible: !!exchange.modelData.agentFiles && !!exchange.modelData.agentStepCount &&
                                    !/(撤回|恢复原文件|冲突)/.test(exchange.modelData.agentStatus || "")
                                enabled: !view.tasks.busy && !view.tasks.agent.loading
                                onClicked: {
                                    if (exchange.undoing) view.tasks.agent.undoRun(exchange.modelData.agentRun)
                                    exchange.undoing = !exchange.undoing
                                }
                            }
                            FlatTool {
                                objectName: "cancelUndo" + exchange.position
                                visible: exchange.undoing; symbols: view.symbols
                                text: "取消"; onClicked: exchange.undoing = false
                            }
                            FlatTool {
                                visible: !exchange.undoing
                                objectName: "viewAgentChanges" + exchange.position
                                symbols: view.symbols; glyph: "\uE943"
                                text: exchange.modelData.agentFiles ? "查看改动  " + exchange.modelData.agentFiles : "执行过程"
                                enabled: !view.tasks.agent.active && !view.tasks.agent.loading
                                onClicked: view.tasks.agent.inspectRun(exchange.modelData.agentRun, false)
                            }
                            FlatTool {
                                objectName: "viewAgentTests" + exchange.position
                                visible: !!exchange.modelData.agentTests && !exchange.undoing
                                symbols: view.symbols; glyph: "\uE9D5"; text: "测试日志"
                                enabled: !view.tasks.agent.active && !view.tasks.agent.loading
                                onClicked: view.tasks.agent.inspectRun(exchange.modelData.agentRun, true)
                            }
                        }
                        RowLayout {
                            width: parent.width; spacing: 1
                            IconAction {
                                objectName: "copyReply" + exchange.position
                                glyph: "\uE8C8"; hint: "复制回复"
                                onClicked: view.tasks["export"](modelData.id,false)
                            }
                            IconAction {
                                id: saveReply
                                objectName: "exportReply" + exchange.position
                                glyph: "\uE896"; hint: "导出回复"
                                onClicked: formats.open()
                                Popup {
                                    id: formats
                                    width: 176; padding: 5; margins: 10
                                    y: saveReply.mapToItem(view,0,0).y >= implicitHeight + 10 ?
                                       -height - 5 : saveReply.height + 5
                                    background: Rectangle { radius: 11; color: ManagerPalette.surface; border.color: ManagerPalette.rule }
                                    contentItem: Column {
                                        Repeater {
                                            model: ["Markdown  ·  .md", "Word  ·  .docx", "PDF  ·  .pdf", "纯文本  ·  .txt"]
                                            delegate: AbstractButton {
                                                required property int index
                                                required property string modelData
                                                objectName: "documentFormat" + exchange.position + "_" + index
                                                width: parent.width; height: 34
                                                hoverEnabled: true
                                                contentItem: LabelText { text: parent.modelData; color: view.ink; leftPadding: 9 }
                                                background: Rectangle { radius: 7; color: parent.hovered || parent.visualFocus ? view.fill : "transparent" }
                                                onClicked: {
                                                    formats.close()
                                                    if (!index) view.tasks["export"](exchange.modelData.id, true)
                                                    else view.tasks.saveDocument(exchange.modelData.id, ["md","docx","pdf","txt"][index])
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            IconAction {
                                objectName: "showRaw" + exchange.position
                                glyph: exchange.raw ? "\uE8A1" : "\uE943"
                                hint: exchange.raw ? "返回排版视图" : "查看 Markdown 原文"
                                onClicked: exchange.raw = !exchange.raw
                            }
                            IconAction {
                                objectName: "reuseReply" + exchange.position
                                glyph: "\uE70F"; hint: "复用到新对话"
                                enabled: !view.tasks.busy
                                onClicked: view.reused(modelData)
                            }
                            LabelText {
                                Layout.leftMargin: 8
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: (modelData.agentCalls === 0 ? "本地执行" : modelData.model || "AI") + (modelData.durationMs !== undefined ?
                                      "   ·   " + view.duration(modelData.durationMs) : "")
                                font.pixelSize: 12
                                ToolTip.visible: modelHover.hovered
                                ToolTip.text: (modelData.provider || "") + "  ·  " + modelData.created +
                                              (modelData.remembered ? "  ·  已保留资料" : "")
                                HoverHandler { id: modelHover }
                            }
                        }
                    }
                }
            }
            Column {
                visible: view.running
                width: stack.width; spacing: 22
                Message {
                    objectName: "pendingMessage"
                    message: view.outgoing.prompt || (view.outgoing.file ? "" : view.outgoing.title || "")
                    fileName: view.outgoing.file || ""
                }
                ReplyBody {
                    objectName: "aiStream"
                    width: parent.width
                    visible: view.running && !!view.tasks.preview
                    tasks: view.tasks; dataModel: view.running ? view.tasks.previewBody : null
                    symbols: view.symbols; position: "Live"; turnId: ""; streaming: true
                }
                RunTrace {
                    objectName: "agentSteps"; width: parent.width
                    visible: view.running && view.tasks.agent.active && entries.length > 0
                    entries: view.tasks.agent.steps
                    running: view.running && view.tasks.agent.active
                    dark: ManagerPalette.digital
                }
                GoalReview {
                    objectName: "liveAcceptance"
                    width: parent.width
                    entries: view.running ? view.tasks.agent.goals : []
                    caption: "验收条件"
                    dark: ManagerPalette.digital
                    expanded: true
                }
                Column {
                    id: inlineReview
                    objectName: "inlineReview"
                    visible: view.running && view.tasks.agent.reviewing
                    width: parent.width; spacing: 9
                    readonly property var review: view.tasks.agent.report
                    LabelText {
                        width: parent.width; color: view.ink
                        text: "预览修改   +" + (inlineReview.review.added||0) + "   −" + (inlineReview.review.removed||0)
                    }
                    Rectangle {
                        width: parent.width; height: Math.min(220, Math.max(64, diffText.contentHeight+22))
                        color: view.fill; radius: 10
                        ScrollView {
                            id: diffScroll; anchors.fill: parent; anchors.margins: 10; clip: true
                            contentWidth: availableWidth; ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                            TextArea {
                                id: diffText; objectName: "inlineReviewText"
                                width: diffScroll.availableWidth; background: null; padding: 0
                                readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap
                                font.family: "Consolas"; font.pixelSize: 13; color: view.ink; textFormat: TextEdit.PlainText
                                text: inlineReview.visible ? (inlineReview.review.files || []).map(function(f) {
                                    return f.path + "\n" + f.diff
                                }).join("\n\n") : ""
                            }
                        }
                    }
                    Row {
                        spacing: 8
                        ActionButton {
                            objectName: "applyInline"; text: "应用修改"; primary: true
                            onClicked: view.tasks.agent.decide(true)
                        }
                        ActionButton {
                            objectName: "skipInline"; text: "取消"; onClicked: view.tasks.agent.decide(false)
                        }
                    }
                }
                ReplyProgress {
                    objectName: "replyProgress"
                    width: Math.min(parent.width, implicitWidth)
                    active: view.running && !view.tasks.agent.reviewing
                    visible: active
                    ink: view.ink; muted: view.muted
                    statusText: view.tasks.agent.active && view.tasks.progressText !== "已等待" ?
                                (view.tasks.progressText.includes("停止") ? "正在停止" : "已用时") : view.tasks.progressText
                    elapsedSeconds: view.tasks.elapsedSeconds
                }
            }
            LabelText {
                objectName: "conversationError"
                width: parent.width; visible: !!view.failure
                text: view.failure
                wrapMode: Text.Wrap; elide: Text.ElideNone; color: ManagerPalette.danger
            }
        }
    }
    IconAction {
        objectName: "scrollToBottom"
        visible: scroll.contentHeight > scroll.height && scroll.contentY < scroll.contentHeight-scroll.height-65
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        implicitWidth: 34; implicitHeight: 34
        hint: "回到最新消息"; glyph: "\uE74B"
        background: Rectangle {
            radius: width/2; color: ManagerPalette.surface; border.color: ManagerPalette.line
        }
        onClicked: view.latest()
    }
}
