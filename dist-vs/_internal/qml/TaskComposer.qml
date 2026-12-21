import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    objectName: "taskComposer"
    implicitWidth: 720
    implicitHeight: content.implicitHeight + content.anchors.topMargin + content.anchors.bottomMargin + frame.anchors.bottomMargin

    property alias text: taskInput.text
    property string placeholderText: ""
    property var skills: []
    property bool hiddenList: false
    property bool browseSkills: false
    readonly property string word: text.trim().slice(1).toLowerCase()
    readonly property bool completing: !busy && !hiddenList && taskInput.activeFocus &&
        /^\s*[/／][a-zA-Z0-9_\-\u3400-\u9fff]*$/.test(text) && taskInput.cursorPosition === taskInput.length
    readonly property var matches: browseSkills && taskInput.activeFocus && !busy ? skills : completing ? skills.filter(function(skill) {
        return skill.name.startsWith(root.word) || skill.title.includes(root.word) ||
               skill.aliases.some(function(alias) { return alias.startsWith(root.word) })
    }) : []
    readonly property bool menuVisible: matches.length > 0
    onTextChanged: { hiddenList = false; browseSkills = false; suggestions.selectedIndex = 0 }

    function completeCommand(index) {
        let item = matches[index]
        if (!item) return
        if (browseSkills) { browseSkills = false; insertCommand(item.name); return }
        text = "/" + item.name + " "
        focusEditor()
    }
    function insertCommand(name) {
        const body = text.replace(/^\s*[/／][\w\u3400-\u9fff-]+(?:\s+|$)/, "").replace(/^\s*[/／]$/, "")
        text = "/" + name + " " + body
        focusEditor()
    }
    function sendOrComplete() {
        if (busy) {
            if (allowFollowUp && text.trim()) queueRequested()
            return
        }
        if (!canSubmit && !browseSkills) return
        if (menuVisible) {
            const item = matches[suggestions.selectedIndex]
            const exact = item && (item.name === word || item.aliases.includes(word))
            if (!exact || !item.empty) {
                completeCommand(suggestions.selectedIndex)
                return
            }
            hiddenList = true
        }
        submitRequested()
    }
    property string fileName: ""
    property var fileLabels: []
    property string folder: ""
    property string access: "full"
    property bool hasProject: false
    readonly property color warning: dark ? "#f3b477" : "#ae561b"
    property bool inChat: false
    property bool stoppingAvailable: false
    property bool allowFollowUp: false
    property bool busy: false
    property bool canSubmit: false
    property bool dark: false
    property color paper: dark ? "#1b1c1f" : "#ffffff"
    property color ink: dark ? "#f2f3f5" : "#1f2328"
    property color muted: dark ? "#9aa1ab" : "#6b7280"
    property color stroke: dark ? "#3a3f47" : "#d9dde4"
    property color hoverColor: dark ? "#2a2d33" : "#f3f4f6"
    property color accent: dark ? "#7aa2f7" : "#2563eb"

    signal submitRequested()
    signal attachRequested()
    signal removeRequested(int index)
    signal folderRequested()
    signal clearFolder()
    signal accessRequested(string mode)
    signal skillsRequested()
    signal settingsRequested()
    signal stopRequested()
    signal queueRequested()

    readonly property real editorHeight: Math.max(inChat ? 32 : 49, Math.min(inChat ? 120 : 152, taskInput.contentHeight))

    property string symbolFont: "Segoe MDL2 Assets"

    component ComposerButton: Button {
        property string hint: ""
        enabled: !root.busy
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        padding: 0
        Layout.alignment: Qt.AlignVCenter
        Accessible.name: hint
        ToolTip.text: hint
        ToolTip.visible: hovered && !pressed
        ToolTip.delay: 550
        Keys.onReturnPressed: function(event) { if (enabled) clicked(); event.accepted = true }
        Keys.onEnterPressed: function(event) { if (enabled) clicked(); event.accepted = true }
    }

    component Picker: Popup {
        padding: 5; margins: 8
        modal: false; focus: true
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        y: root.inChat || parent.mapToItem(null, 0, 0).y > height + 12 ? -height - 7 : parent.height + 7
        background: Rectangle {
            radius: 13; color: root.paper; border.color: root.stroke
            Rectangle {
                z: -1; anchors.fill: parent; anchors.margins: -2; anchors.topMargin: 2; anchors.bottomMargin: -4
                radius: 14; color: "#09000000"
            }
        }
    }
    component Choice: AbstractButton {
        id: choice
        property string glyph: ""
        property string note: ""
        property string shortcut: ""
        property bool chosen: false
        property bool caution: false
        width: parent.width; height: note ? 56 : 37
        hoverEnabled: true; padding: 0
        Accessible.name: text + (note ? "，" + note : "")
        opacity: enabled ? 1 : 0.45
        Keys.onReturnPressed: clicked()
        Keys.onEnterPressed: clicked()
        background: Rectangle {
            radius: 8; color: choice.hovered || choice.visualFocus ? root.hoverColor : "transparent"
        }
        contentItem: RowLayout {
            spacing: 10
            Text {
                Layout.leftMargin: 11; Layout.preferredWidth: 17
                horizontalAlignment: Text.AlignHCenter
                text: choice.glyph; color: choice.caution ? root.warning : root.ink
                font.family: root.symbolFont; font.pixelSize: 15
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 3
                Text {
                    Layout.fillWidth: true; text: choice.text
                    font.pixelSize: 14; color: root.ink; textFormat: Text.PlainText; elide: Text.ElideRight
                }
                Text {
                    visible: !!choice.note; Layout.fillWidth: true; text: choice.note
                    font.pixelSize: 12; color: root.muted; textFormat: Text.PlainText; elide: Text.ElideRight
                }
            }
            Text {
                Layout.rightMargin: 10; text: choice.chosen ? "\uE73E" : choice.shortcut
                font.family: choice.chosen ? root.symbolFont : "Segoe UI"
                font.pixelSize: 12; color: choice.chosen ? root.ink : root.muted
            }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }
    component Separator: Item {
        width: parent.width; height: 9
        Rectangle { anchors.centerIn: parent; width: parent.width-14; height: 1; color: root.stroke }
    }
    Picker {
        id: plusMenu; objectName: "composerPlusMenu"
        parent: addBrief
        x: -4; width: 246
        contentItem: Column {
            Choice {
                objectName: "addFiles"; text: "添加文件或图片"; glyph: "\uE723"
                onClicked: { plusMenu.close(); root.attachRequested() }
            }
            Choice {
                objectName: "addFolder"; text: "选择项目文件夹"; glyph: "\uE8B7"
                enabled: root.hasProject
                onClicked: { plusMenu.close(); root.folderRequested() }
            }
            Separator {}
            Choice {
                objectName: "planFromPlus"; text: "计划模式"; glyph: "\uE9D5"; shortcut: "/plan"
                onClicked: { plusMenu.close(); root.insertCommand("plan") }
            }
            Choice {
                objectName: "skillFromPlus"; text: "使用技能"; glyph: "\uE74C"; shortcut: "/"
                onClicked: {
                    plusMenu.close()
                    root.focusEditor()
                    suggestions.selectedIndex = 0
                    root.skillsRequested()
                    root.browseSkills = true
                }
            }
            Choice {
                objectName: "testFromPlus"; text: "运行项目测试"; glyph: "\uE768"; shortcut: "/test"
                enabled: root.hasProject && root.access !== "read" && !root.text.trim() && !root.fileName
                onClicked: { plusMenu.close(); root.text = "/test"; root.submitRequested() }
            }
            Separator {}
            Choice {
                objectName: "settingsFromPlus"; text: "执行设置"; glyph: "\uE713"; shortcut: "/scope"
                enabled: root.hasProject
                onClicked: { plusMenu.close(); root.settingsRequested() }
            }
        }
    }
    Picker {
        id: accessMenu; objectName: "composerAccessMenu"
        parent: accessButton
        x: -5; width: 324
        contentItem: Column {
            Text {
                width: parent.width; height: 31; leftPadding: 12; topPadding: 6
                text: "当前项目的访问权限"; color: root.muted; font.pixelSize: 12
            }
            Choice {
                objectName: "accessRead"; text: "只读"; glyph: "\uE7B3"
                note: "查看代码，不修改文件或运行命令"
                chosen: root.access === "read"; onClicked: root.pickAccess("read")
            }
            Choice {
                objectName: "accessWorkspace"; text: "默认权限"; glyph: "\uEA18"
                note: "修改源码和运行测试，保护已有测试与配置"
                chosen: root.access === "workspace"; onClicked: root.pickAccess("workspace")
            }
            Choice {
                objectName: "accessFull"; text: "完全访问"; glyph: "\uE785"; caution: true
                note: "可改项目源码、测试和配置，自动运行验证"
                chosen: root.access === "full"; onClicked: root.pickAccess("full")
            }
            Separator {}
            Text {
                width: parent.width; leftPadding: 12; rightPadding: 10; topPadding: 3; bottomPadding: 9
                text: "测试以当前账户运行，请只在可信项目中启用。"
                font.pixelSize: 12; color: root.muted; wrapMode: Text.Wrap
            }
        }
    }
    function pickAccess(value) {
        accessMenu.close()
        accessRequested(value)
        focusEditor()
    }

    function focusEditor() {
        taskInput.forceActiveFocus()
        taskInput.cursorPosition = taskInput.length
    }

    function keepCursorVisible() {
        if (editorFlick.contentHeight <= editorFlick.height) {
            editorFlick.contentY = 0
            return
        }
        var cursor = taskInput.cursorRectangle
        var top = cursor.y
        var bottom = cursor.y + cursor.height
        if (top < editorFlick.contentY)
            editorFlick.contentY = Math.max(0, top)
        else if (bottom > editorFlick.contentY + editorFlick.height)
            editorFlick.contentY = Math.min(editorFlick.contentHeight - editorFlick.height, bottom - editorFlick.height)
    }

    Rectangle {
        id: frame
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 2
        radius: 20
        color: root.paper
        border.width: 1
        border.color: root.busy ? root.accent : taskInput.activeFocus ? Qt.tint(root.stroke, Qt.rgba(root.ink.r, root.ink.g, root.ink.b, 0.085)) : root.stroke
        antialiasing: true

        ColumnLayout {
            id: content
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.leftMargin: 18
            anchors.rightMargin: 18
            anchors.topMargin: root.inChat ? 15 : 20
            anchors.bottomMargin: root.inChat ? 9 : 13
            spacing: root.inChat ? 7 : 12

            Flow {
                id: attachmentRow
                objectName: "attachmentRow"
                visible: root.fileLabels.length > 0 || !!root.folder
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: (root.folder ? [root.folder === "." ? "整个项目" : root.folder] : []).concat(root.fileLabels)
                    delegate: Rectangle {
                        id: chip
                        required property int index
                        required property string modelData
                        readonly property bool directory: !!root.folder && index === 0
                        readonly property int fileIndex: index - (root.folder ? 1 : 0)
                        radius: 8; height: 30; color: root.hoverColor
                        width: Math.min(attachmentRow.width, Math.min(245, chipName.implicitWidth+63))
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 9; anchors.rightMargin: 3; spacing: 6
                            Text {
                                text: chip.directory ? "\uE8B7" : "\uE8A5"
                                font.family: root.symbolFont; font.pixelSize: 14; color: root.muted
                            }
                            Text {
                                id: chipName; Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: chip.modelData; color: root.ink; font.pixelSize: 12; textFormat: Text.PlainText
                                elide: Text.ElideMiddle
                                ToolTip.visible: hoveredName.hovered; ToolTip.text: text
                                HoverHandler { id: hoveredName }
                            }
                            ComposerButton {
                                objectName: chip.directory ? "clearFolder" : chip.fileIndex ? "removeFile" + chip.fileIndex : "removeBrief"
                                hint: chip.directory ? "移除本轮目录限制" : "移除附件"
                                Layout.preferredWidth: 22; Layout.preferredHeight: 22
                                onClicked: chip.directory ? root.clearFolder() : root.removeRequested(chip.fileIndex)
                                contentItem: Text {
                                    text: "×"; color: root.muted; font.pixelSize: 16
                                    horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle { radius: 10; color: parent.hovered ? root.paper : "transparent" }
                            }
                        }
                    }
                }
            }

            Flickable {
                id: editorFlick
                objectName: "editorScroll"
                Layout.fillWidth: true
                Layout.preferredHeight: root.editorHeight
                clip: true
                contentWidth: width
                contentHeight: taskInput.height
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                interactive: contentHeight > height

                ScrollBar.vertical: ScrollBar {
                    policy: editorFlick.contentHeight > editorFlick.height + 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
                    visible: editorFlick.contentHeight > editorFlick.height + 1
                    width: 5
                    padding: 0
                    background: null
                    contentItem: Rectangle {
                        implicitWidth: 5
                        radius: 2.5
                        color: root.muted
                        opacity: 0.48
                    }
                }

                TextArea {
                    id: taskInput
                    objectName: "taskInput"
                    width: Math.max(0, editorFlick.width - 8)
                    height: Math.max(root.editorHeight, contentHeight)
                    padding: 0
                    background: null
                    color: root.ink
                    placeholderText: root.placeholderText
                    placeholderTextColor: root.muted
                    font.pixelSize: 15
                    wrapMode: TextEdit.Wrap
                    textFormat: TextEdit.PlainText
                    selectByMouse: true
                    selectByKeyboard: true
                    readOnly: root.busy && !root.allowFollowUp
                    activeFocusOnTab: true
                    onActiveFocusChanged: if (!activeFocus) root.browseSkills = false
                    selectionColor: root.accent
                    selectedTextColor: root.paper

                    Keys.priority: Keys.BeforeItem
                    Keys.onPressed: (event) => {
                        if (taskInput.inputMethodComposing || taskInput.preeditText.length > 0)
                            return
                        if (root.menuVisible && event.modifiers === Qt.NoModifier) {
                            if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
                                const total = root.matches.length
                                suggestions.selectedIndex = (suggestions.selectedIndex + total +
                                    (event.key === Qt.Key_Down ? 1 : -1)) % total
                                event.accepted = true
                                return
                            }
                            if (event.key === Qt.Key_Tab || event.key === Qt.Key_Escape) {
                                if (event.key === Qt.Key_Tab) root.completeCommand(suggestions.selectedIndex)
                                else { root.hiddenList = true; root.browseSkills = false }
                                event.accepted = true
                                return
                            }
                        }
                        if ((event.key !== Qt.Key_Return && event.key !== Qt.Key_Enter) || (event.modifiers & Qt.ShiftModifier))
                            return
                        event.accepted = true
                        root.sendOrComplete()
                    }
                    onCursorRectangleChanged: root.keepCursorVisible()
                    onContentHeightChanged: Qt.callLater(root.keepCursorVisible)
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                spacing: 6

                ComposerButton {
                    id: addBrief
                    objectName: "addBrief"
                    hint: "添加文件、选择目录或使用技能"
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 34
                    onClicked: { root.hiddenList = true; root.browseSkills = false; plusMenu.open() }
                    contentItem: Text {
                        text: "\uE710"
                        color: addBrief.hovered || addBrief.visualFocus ? root.ink : root.muted
                        font.family: root.symbolFont
                        font.pixelSize: 17
                        font.weight: Font.Medium
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: width / 2
                        color: addBrief.pressed ? Qt.darker(root.hoverColor, 1.05) : (addBrief.hovered || addBrief.visualFocus ? root.hoverColor : "transparent")
                        border.width: addBrief.visualFocus ? 1.5 : 0
                        border.color: root.accent
                        antialiasing: true
                    }
                }

                ComposerButton {
                    id: accessButton
                    objectName: "accessButton"
                    readonly property color tone: root.access === "full" ? root.warning : root.muted
                    hint: root.access === "read" ? "只读分析" :
                          root.access === "full" ? "完全访问当前项目，可修改源码、测试与配置" : "修改源码并运行测试"
                    Layout.preferredHeight: 32
                    Layout.preferredWidth: accessContent.implicitWidth + 18
                    onClicked: { root.hiddenList = true; root.browseSkills = false; accessMenu.open() }
                    background: Rectangle {
                        radius: 9
                        color: accessButton.hovered || accessButton.visualFocus || accessMenu.visible ? root.hoverColor : "transparent"
                    }
                    contentItem: Item {
                        Row {
                            id: accessContent; spacing: 6; anchors.centerIn: parent
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                font.family: root.symbolFont; font.pixelSize: 14
                                color: accessButton.tone
                                text: root.access === "read" ? "\uE7B3" : root.access === "full" ? "\uE785" : "\uEA18"
                            }
                            Text {
                                objectName: "accessLabel"; font.pixelSize: 13; color: accessButton.tone
                                text: root.access === "full" ? "完全访问" : root.access === "read" ? "只读" : "默认权限"
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                color: accessButton.tone; font.pixelSize: 10; font.family: root.symbolFont; text: "\uE70D"
                            }
                        }
                    }
                }
                Item { Layout.fillWidth: true }
                RowLayout {
                    objectName: "busyHint"
                    visible: root.busy && !root.stoppingAvailable
                    spacing: 6
                    Layout.alignment: Qt.AlignVCenter

                    Rectangle {
                        Layout.preferredWidth: 6
                        Layout.preferredHeight: 6
                        Layout.alignment: Qt.AlignVCenter
                        radius: 3
                        color: root.accent
                        antialiasing: true
                    }

                    Text {
                        visible: root.busy
                        text: "处理中…"
                        color: root.muted
                        font.pixelSize: 12
                        Layout.alignment: Qt.AlignVCenter
                    }
                }

                ComposerButton {
                    id: queueButton
                    objectName: "queueFollowUp"
                    visible: root.allowFollowUp && !!root.text.trim()
                    enabled: root.allowFollowUp
                    hint: "本轮结束后接着发送  Enter"
                    Layout.preferredWidth: 54; Layout.preferredHeight: 30
                    onClicked: root.queueRequested()
                    contentItem: Text {
                        text: "排队"; color: root.ink; font.pixelSize: 13
                        verticalAlignment: Text.AlignVCenter; horizontalAlignment: Text.AlignHCenter
                    }
                    background: Rectangle { radius: 15; color: root.hoverColor }
                }

                ComposerButton {
                    id: submitTask
                    objectName: root.stoppingAvailable ? "stopGenerating" : "submitTask"
                    hint: root.stoppingAvailable ? "停止生成" : root.busy ? "处理中…" : "发送  Enter"
                    enabled: root.stoppingAvailable || (root.canSubmit && !root.busy)
                    Layout.preferredWidth: 34
                    Layout.preferredHeight: 34
                    onClicked: {
                        if (root.stoppingAvailable)
                            root.stopRequested()
                        else if (root.canSubmit && !root.busy)
                            root.sendOrComplete()
                    }
                    contentItem: Text {
                        text: root.stoppingAvailable ? "" : "\uE74A"
                        Rectangle {
                            anchors.centerIn: parent
                            visible: root.stoppingAvailable
                            width: 12; height: 12; radius: 2; color: root.paper
                        }
                        color: root.paper
                        font.family: root.symbolFont
                        font.pixelSize: 17
                        font.weight: Font.Bold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: width / 2
                        color: submitTask.enabled ? root.ink : (root.dark ? "#607383" : "#babcc1")
                        border.width: submitTask.visualFocus ? 2 : 0
                        border.color: root.accent
                        antialiasing: true
                    }
                }
            }
        }
    }

    SlashList {
        id: suggestions
        objectName: "skillSuggestions"
        visible: root.menuVisible
        entries: root.matches
        dark: root.dark
        width: root.width
        height: Math.min(implicitHeight, Math.max(110, root.inChat ? root.mapToItem(null, 0, 0).y - 72 :
            (root.Window.window ? root.Window.window.height : 680) - root.mapToItem(null, 0, root.height).y - 18))
        y: root.inChat ? -height - 7 : root.height + 5
        z: 4
        onChosen: function(index) { root.completeCommand(index) }
    }
    Rectangle {
        id: shadow
        z: -1
        x: 10
        y: 2
        width: root.width - 20
        height: frame.height
        radius: 20
        color: "#000000"
        opacity: root.dark ? 0.28 : 0.055
        antialiasing: true
    }
}
