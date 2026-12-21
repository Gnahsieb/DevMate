import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Popup {
    id: panel
    objectName: "modelDialog"
    required property var models
    signal applied(string message)

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(570, parent.width - 36)
    height: Math.min(552, parent.height - 24)
    modal: true
    focus: true
    padding: 24
    closePolicy: Popup.CloseOnEscape
    background: Rectangle {
        color: ManagerPalette.surface
        radius: 19
        border.color: ManagerPalette.line
    }
    readonly property var providers: models.providers
    readonly property bool checking: !!models.checking
    property string pid: ""
    property var original: ({})
    property string message: ""
    property string kind: ""
    property var names: []
    property bool replaceKey: false
    readonly property bool sameAddress: address.text.trim().replace(/\/+$/, "") === original.base
    readonly property bool keepKey: !!original.hasKey && sameAddress && !replaceKey

    function invalidate(clearList) {
        message = ""
        kind = ""
        if (clearList) names = []
    }
    function loadProfile(i) {
        pid = providers[i].id
        original = models.profile(pid)
        address.text = original.base
        modelName.text = original.model
        streamOutput.checked = original.stream
        keyField.text = ""
        replaceKey = false
        invalidate(true)
    }
    function showError(msg) {
        kind = "error"
        message = msg
    }
    function runProbe(listing) {
        invalidate(listing)
        models.probe(pid, address.text, modelName.text, keyField.text, !keepKey, listing, streamOutput.checked)
    }
    function save() {
        let issue = models.save(pid, address.text, modelName.text, keyField.text, !keepKey, streamOutput.checked)
        if (issue) { showError(issue); return }
        close()
        applied("已启用模型 " + models.model)
    }
    function showList() {
        filterBox.text = ""
        resultsList.positionViewAtBeginning()
        results.open()
    }
    onAboutToShow: {
        let k = providers.findIndex(function(v) { return v.id === models.active })
        provider.currentIndex = Math.max(k,0)
        loadProfile(provider.currentIndex)
    }
    onClosed: {
        models.cancel()
        keyField.text = ""
        names = []
    }
    Connections {
        target: panel.models
        function onChecked(status, text, entries) {
            panel.kind = status
            panel.message = text
            if (status === "list" && entries.length) {
                panel.names = entries
                panel.showList()
            }
        }
    }

    component LabelText: Text {
        color: ManagerPalette.ink
        font.pixelSize: 13
        font.weight: Font.DemiBold
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
    }
    component Hint: LabelText {
        color: ManagerPalette.muted
        font.weight: Font.Normal
        font.pixelSize: 12
        wrapMode: Text.Wrap
        lineHeight: 1.22
    }
    component Edit: Field {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        implicitHeight: 39
        placeholderTextColor: ManagerPalette.muted
        enabled: !panel.checking
        selectByMouse: true
    }
    component SmallLink: AbstractButton {
        id: link
        implicitHeight: 24
        implicitWidth: contentItem.implicitWidth + 8
        hoverEnabled: true
        contentItem: LabelText {
            text: link.text
            color: ManagerPalette.accent
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            font.underline: link.hovered || link.visualFocus
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            LabelText { text: "模型设置"; font.pixelSize: 21; font.weight: Font.Bold }
            Item { Layout.fillWidth: true }
            AbstractButton {
                objectName: "closeModels"
                Accessible.name: "关闭模型设置"
                implicitWidth: 32; implicitHeight: 32
                hoverEnabled: true
                contentItem: LabelText {
                    text: "×"; font.pixelSize: 22; color: ManagerPalette.muted
                    horizontalAlignment: Text.AlignHCenter
                }
                background: Rectangle { radius: 8; color: parent.hovered ? ManagerPalette.surface2 : "transparent" }
                onClicked: panel.close()
            }
        }
        Hint {
            Layout.topMargin: 4; Layout.bottomMargin: 16; Layout.fillWidth: true
            text: "使用兼容 Chat Completions 的接口。密钥由当前 Windows 账号加密保存。"
        }
        LabelText { text: "服务商"; Layout.bottomMargin: 7 }
        ToolChoice {
            id: provider; objectName: "modelProvider"
            enabled: !panel.checking
            Layout.fillWidth: true
            model: panel.providers.map(function(v) { return v.name })
            onActivated: function(index) { panel.loadProfile(index) }
        }
        LabelText { text: "接口地址"; Layout.topMargin: 14; Layout.bottomMargin: 7 }
        Edit {
            id: address; objectName: "modelAddress"
            Accessible.name: "接口地址"
            maximumLength: 1024
            placeholderText: "https://服务地址/v1"
            onTextEdited: {
                if (keyField.text) keyField.text = ""
                panel.invalidate(true)
            }
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 10; Layout.bottomMargin: 4
            LabelText { text: "API Key" }
            Hint { text: panel.pid === "custom" || panel.pid === "ollama" ? "无鉴权可留空" : "" }
            Item { Layout.fillWidth: true }
            SmallLink {
                objectName: "changeSavedKey"
                visible: !!panel.original.hasKey && panel.sameAddress
                enabled: !panel.checking
                text: panel.replaceKey ? "继续用已存密钥" : "更换密钥"
                onClicked: {
                    panel.replaceKey = !panel.replaceKey
                    keyField.text = ""
                    panel.invalidate(true)
                    if (panel.replaceKey) keyField.forceActiveFocus()
                }
            }
        }
        Edit {
            id: keyField; objectName: "modelKey"
            Accessible.name: "API Key"
            maximumLength: 4096
            echoMode: TextInput.Password
            inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
            placeholderText: panel.keepKey ? "已加密保存，留空继续使用" :
                panel.original.hasKey && !panel.sameAddress ? "接口已变更，请填写新地址的密钥" : "粘贴服务商提供的 API Key"
            onTextEdited: panel.invalidate(true)
        }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 10; Layout.bottomMargin: 4
            LabelText { text: "模型 ID" }
            Item { Layout.fillWidth: true }
            SoftCheck {
                id: streamOutput; objectName: "streamOutput"
                text: "流式回复"
                enabled: !panel.checking
                ToolTip.text: "边生成边显示。接口只支持一次性返回时可关闭。"
                ToolTip.visible: hovered; ToolTip.delay: 400
                onClicked: panel.invalidate(false)
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 9
            Edit {
                id: modelName; objectName: "modelName"
                Accessible.name: "模型 ID"
                maximumLength: 192
                placeholderText: "填写模型 ID，或从接口获取"
                rightPadding: chooseModel.visible ? 52 : 13
                onTextEdited: panel.invalidate(false)
                SmallLink {
                    id: chooseModel; objectName: "chooseFetchedModel"
                    visible: !!panel.names.length
                    anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                    text: "选择"; onClicked: panel.showList()
                }
            }
            ActionButton {
                objectName: "loadModels"
                text: models.checking === "list" ? "获取中" : "获取列表"
                busy: models.checking === "list"
                enabled: !panel.checking
                onClicked: panel.runProbe(true)
            }
        }
        Hint {
            id: feedback; objectName: "modelFeedback"
            Layout.fillWidth: true; Layout.topMargin: 10; Layout.alignment: Qt.AlignTop
            color: models.issue || panel.kind === "error" ? ManagerPalette.danger :
                panel.kind === "success" ? ManagerPalette.success : ManagerPalette.muted
            text: models.issue || (panel.checking ? (models.checking === "list" ? "正在获取可用模型…" : "正在等待模型回复…") :
                  panel.message || (panel.pid === "qwen" ?
                    "请核对百炼工作空间和地域对应的接口地址。测试只发送简短问候，可能产生少量费用。" :
                    "测试会发送一条简短请求，可能产生少量费用。启用后，任务内容会发给所选服务。"))
        }
        Item { Layout.fillHeight: true; Layout.minimumHeight: 5 }
        Rectangle { Layout.fillWidth: true; height: 1; color: ManagerPalette.line }
        RowLayout {
            Layout.fillWidth: true; Layout.topMargin: 15; spacing: 9
            SmallLink {
                objectName: "forgetModel"
                visible: !!panel.original.saved && !panel.checking
                text: "移除此配置"
                onClicked: confirmForget.open()
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                objectName: "testModel"
                text: panel.checking ? "停止请求" : "测试连接"
                onClicked: {
                    if (panel.checking) { models.cancel(); panel.invalidate(false) }
                    else panel.runProbe(false)
                }
            }
            ActionButton {
                objectName: "saveModel"; primary: true; text: "保存并启用"
                enabled: !panel.checking && !models.issue
                onClicked: panel.save()
            }
        }
    }
    Popup {
        id: results
        objectName: "fetchedModels"
        parent: modelName
        width: parent.width
        height: Math.min(280, 68 + Math.max(1, resultsList.count)*36)
        x: 0; y: -height - 5; padding: 7
        focus: true
        onOpened: filterBox.forceActiveFocus()
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: 12; color: ManagerPalette.surface; border.color: ManagerPalette.line }
        contentItem: ColumnLayout {
            spacing: 6
            Edit {
                id: filterBox; objectName: "modelSearch"
                implicitHeight: 34; placeholderText: "搜索模型"
                onTextChanged: resultsList.currentIndex = 0
                Keys.onDownPressed: resultsList.incrementCurrentIndex()
                Keys.onUpPressed: resultsList.decrementCurrentIndex()
                onAccepted: if (resultsList.currentItem) resultsList.currentItem.clicked()
            }
            ListView {
                id: resultsList
                Layout.fillHeight: true; Layout.fillWidth: true
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                model: panel.names.filter(function(v) { return v.toLowerCase().includes(filterBox.text.trim().toLowerCase()) })
                ScrollBar.vertical: ScrollBar {}
                Hint { visible: !resultsList.count; anchors.centerIn: parent; text: "没有匹配模型" }
                delegate: ItemDelegate {
                    required property string modelData
                    required property int index
                    objectName: "fetchedModel" + index
                    height: 36; width: resultsList.width
                    hoverEnabled: true
                    contentItem: LabelText { text: modelData; elide: Text.ElideMiddle; font.weight: Font.Normal }
                    background: Rectangle {
                        radius: 7
                        color: parent.hovered || parent.ListView.isCurrentItem ? ManagerPalette.surface2 : "transparent"
                    }
                    onClicked: {
                        modelName.text = modelData
                        panel.invalidate(false)
                        results.close()
                    }
                }
            }
        }
    }
    Popup {
        id: confirmForget
        parent: Overlay.overlay; anchors.centerIn: parent; width: 372
        padding: 22; modal: true; focus: true
        background: Rectangle { radius: 15; color: ManagerPalette.surface; border.color: ManagerPalette.line }
        contentItem: ColumnLayout {
            spacing: 16
            LabelText { text: "移除模型配置？"; font.pixelSize: 17 }
            Hint { Layout.fillWidth: true; text: "此服务的密钥和最近模型将从本机移除，已保存的任务会保留。" }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: confirmForget.close() }
                ActionButton {
                    objectName: "confirmForgetModel"
                    text: "移除"; danger: true
                    onClicked: {
                        confirmForget.close()
                        let error = models.forget(panel.pid)
                        if (error) { panel.showError(error); return }
                        panel.loadProfile(provider.currentIndex)
                        panel.message = "已移除此服务的模型和密钥"
                    }
                }
            }
        }
    }
}
