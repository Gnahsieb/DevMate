import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import "controls"

ApplicationWindow {
    id: window
    objectName: "mainWindow"
    visible: true
    width: 1280; height: 790
    minimumWidth: 1050; minimumHeight: 650
    title: manager.windowTitle
    onClosing: Qt.quit()
    readonly property bool digital: ManagerPalette.digital
    readonly property color bg: ManagerPalette.bg
    readonly property color surface: ManagerPalette.surface
    readonly property color surface2: ManagerPalette.surface2
    readonly property color ink: ManagerPalette.ink
    readonly property color muted: ManagerPalette.muted
    readonly property color accent: ManagerPalette.accent
    readonly property color line: ManagerPalette.line
    property int clearPublishIndex: -1
    property string clearPublishName: ""
    readonly property bool studioOpen: !studio.managing
    color: bg

    function cardRect(colorValue) { return colorValue }

    component IntervalSpin: SpinBox {
        id: spin
        from: 5; to: 240; stepSize: 5; editable: true
        implicitWidth: 154; implicitHeight: 40
        textFromValue: function(value) { return String(value) }
        valueFromText: function(text) { return Math.max(from, Math.min(to, parseInt(text) || from)) }
        contentItem: TextInput {
            text: spin.textFromValue(spin.value); color: ink; selectionColor: accent
            font.pixelSize: 14; font.weight: Font.DemiBold
            leftPadding: 0; rightPadding: 0
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            readOnly: !spin.editable; validator: IntValidator { bottom: spin.from; top: spin.to }
        }
        down.indicator: Rectangle {
            x: 1; y: 1; width: 36; height: spin.height - 2
            radius: 9; color: spin.down.pressed ? Qt.darker(surface2, 1.08) : spin.down.hovered ? surface2 : "transparent"
            Text { anchors.centerIn: parent; text: "−"; color: spin.enabled ? ink : muted; font.pixelSize: 19 }
        }
        up.indicator: Rectangle {
            x: spin.width - width - 1; y: 1; width: 36; height: spin.height - 2
            radius: 9; color: spin.up.pressed ? Qt.darker(surface2, 1.08) : spin.up.hovered ? surface2 : "transparent"
            Text { anchors.centerIn: parent; text: "+"; color: spin.enabled ? ink : muted; font.pixelSize: 19 }
        }
        background: Rectangle { radius: 10; color: surface; border.width: 1; border.color: spin.activeFocus ? accent : line }
    }

    component PublishProgress: Item {
        id: progress
        property bool running: true
        implicitHeight: 76
        Rectangle {
            anchors.fill: parent; radius: 15; color: surface2; border.width: 1; border.color: line
            Rectangle {
                x: 14; y: 43; width: parent.width - 28; height: 10; radius: 5
                color: digital ? "#0A1D2D" : "#E5E9F3"
                clip: true
                Rectangle {
                    id: pulse; y: 0; height: parent.height; width: Math.max(100, parent.width * 0.30)
                    visible: progress.running
                    radius: 5
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0; color: Qt.rgba(accent.r, accent.g, accent.b, 0.10) }
                        GradientStop { position: 0.5; color: accent }
                        GradientStop { position: 1; color: Qt.rgba(accent.r, accent.g, accent.b, 0.10) }
                    }
                    SequentialAnimation on x {
                        running: progress.running; loops: Animation.Infinite
                        NumberAnimation { from: -pulse.width; to: pulse.parent.width; duration: 1450; easing.type: Easing.InOutCubic }
                    }
                }
                Rectangle { anchors.fill: parent; radius: 5; color: "#35B889"; visible: !progress.running }
            }
            Row {
                x: 15; y: 12; spacing: 9
                Rectangle {
                    width: 18; height: 18; radius: 9; color: progress.running ? accent : "#35B889"
                    Text {
                        id: runningGlyph; anchors.centerIn: parent; text: "↻"; visible: progress.running
                        color: digital ? "#062239" : "white"; font.pixelSize: 12; font.weight: Font.Bold
                        RotationAnimation on rotation { running: progress.running; loops: Animation.Infinite; from: 0; to: 360; duration: 1100 }
                    }
                    Text { anchors.centerIn: parent; text: "✓"; visible: !progress.running; rotation: 0; color: "white"; font.pixelSize: 12; font.weight: Font.Bold }
                }
                Text { text: progress.running ? "正在构建发布产物" : "构建流程已结束"; color: ink; font.pixelSize: 14; font.weight: Font.DemiBold }
            }
        }
    }

    component WhalePet: Item {
        id: pet
        width: 260; height: 270
        property string pose: "idle"
        property string phrase: "今天也一起把项目照顾好吧~"
        property bool talking: true
        property bool collapsed: false
        property int dockSide: 0
        property bool dragging: false

        function sourceForPose() {
            if (collapsed) return "assets/whale-peek.png"
            if (pose === "drink") return "assets/whale-drink.png"
            if (pose === "stretch") return "assets/whale-stretch.png"
            if (pose === "run") return "assets/whale-run.png"
            if (pose === "fall") return "assets/whale-fall.png"
            return "assets/whale-hip.png"
        }

        function say(message) {
            phrase = message
            talking = true
            hideBubble.restart()
        }
        function remind(kind) {
            collapsed = false
            if (dockSide !== 0) x = dockSide < 0 ? 8 : window.width - width - 8
            pose = kind
            if (kind === "drink") say("喝水时间到啦！先喝几口水再继续吧~")
            else say("坐得有点久啦，起来伸伸腰、走一走吧！")
            reminderMotion.restart()
            returnToEdge.restart()
        }
        function randomMoment() {
            if (collapsed || Math.random() > 0.34) return
            pose = Math.random() < 0.78 ? "idle" : "run"
            var words = [
                "小鲸娘正在看守工作区！", "今天也会顺利发布的！", "尾巴雷达：项目状态良好~"
            ]
            say(words[Math.floor(Math.random() * words.length)])
        }
        function finishDrag() {
            dragging = false
            y = Math.max(8, Math.min(window.height - height - 8, y))
            if (x < 44) {
                dockSide = -1; collapsed = true; x = -width + 68; talking = false
            } else if (x + width > window.width - 44) {
                dockSide = 1; collapsed = true; x = window.width - 68; talking = false
            } else {
                dockSide = 0; collapsed = false
                x = Math.max(8, Math.min(window.width - width - 8, x))
            }
        }
        function expandFromEdge() {
            if (!collapsed) return
            collapsed = false
            x = dockSide < 0 ? 8 : window.width - width - 8
            say("我出来啦~ 拖到窗口边缘可以让我收起来。")
        }

        Timer { id: hideBubble; interval: 4800; onTriggered: pet.talking = false }
        Timer { interval: 45000; repeat: true; running: pet.visible; onTriggered: pet.randomMoment() }
        Timer { id: returnToEdge; interval: 9000; onTriggered: { pet.pose = "idle"; if (pet.dockSide !== 0) { pet.collapsed = true; pet.x = pet.dockSide < 0 ? -pet.width + 68 : window.width - 68; pet.talking = false } } }
        SequentialAnimation {
            id: reminderMotion
            NumberAnimation { target: petImage; property: "rotation"; to: -4; duration: 180; easing.type: Easing.OutBack }
            NumberAnimation { target: petImage; property: "rotation"; to: 4; duration: 260; easing.type: Easing.InOutQuad }
            NumberAnimation { target: petImage; property: "rotation"; to: 0; duration: 180; easing.type: Easing.OutQuad }
        }

        Rectangle {
            id: bubble
            x: pet.dockSide < 0 ? 62 : 0; y: 0; width: 190; height: 68; radius: 16
            color: surface; border.width: 1; border.color: line
            opacity: pet.talking ? 1 : 0; scale: pet.talking ? 1 : 0.88
            transformOrigin: Item.BottomRight
            Behavior on opacity { NumberAnimation { duration: 180 } }
            Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }
            Rectangle { x: 164; y: 52; width: 14; height: 14; rotation: 45; color: surface; border.color: line }
            Rectangle { x: 161; y: 48; width: 18; height: 12; color: surface }
            Text {
                anchors.fill: parent; anchors.margins: 11; text: pet.phrase
                color: ink; font.pixelSize: 12; wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
            }
        }
        Image {
            id: petImage
            x: pet.collapsed ? (pet.dockSide < 0 ? 190 : -90) : 102
            y: pet.collapsed ? 50 : 58
            width: pet.collapsed ? 160 : 148; height: pet.collapsed ? 180 : 205
            fillMode: Image.PreserveAspectFit
            mirror: pet.collapsed && pet.dockSide < 0
            source: pet.sourceForPose()
            property real bounce: 0
            transform: Translate { y: petImage.bounce }
            SequentialAnimation on bounce {
                running: pet.visible && !pet.collapsed; loops: Animation.Infinite
                NumberAnimation { to: -5; duration: pet.pose === "run" ? 300 : 950; easing.type: Easing.OutQuad }
                NumberAnimation { to: 1; duration: pet.pose === "run" ? 300 : 950; easing.type: Easing.InQuad }
            }
            MouseArea {
                anchors.fill: parent; cursorShape: Qt.PointingHandCursor; hoverEnabled: true
                drag.target: pet; drag.axis: Drag.XAndYAxis
                drag.minimumX: -pet.width + 68; drag.maximumX: window.width - 68
                drag.minimumY: 0; drag.maximumY: window.height - pet.height
                onPressed: { pet.dragging = true; if (pet.collapsed) pet.expandFromEdge() }
                onReleased: pet.finishDrag()
                onClicked: {
                    if (pet.dragging) return
                    pet.pose = Math.random() < 0.82 ? "idle" : "run"
                    var replies = ["嘿嘿，被发现啦！", "小鲸娘会一直陪着你的~", "摸摸收到！精神满满！", "要一起打开新项目吗？"]
                    pet.say(replies[Math.floor(Math.random() * replies.length)])
                }
                onEntered: petImage.scale = 1.035
                onExited: petImage.scale = 1
            }
            Behavior on scale { NumberAnimation { duration: 160; easing.type: Easing.OutBack } }
            Behavior on x { enabled: !pet.dragging; NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
        }
        Behavior on x { enabled: !pet.dragging; NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
    }

    Item {
        id: feedbackToast
        parent: Overlay.overlay
        z: 1000
        property string kind: "success"
        property string message: ""
        property bool showing: false
        width: Math.min(window.width-48, Math.max(360,toastText.implicitWidth+96)); height: 64
        anchors.horizontalCenter: parent.horizontalCenter
        y: showing ? 24 : -76
        opacity: showing ? 1 : 0
        scale: showing ? 1 : 0.94
        Behavior on y { NumberAnimation { duration: 260; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Behavior on scale { NumberAnimation { duration: 240; easing.type: Easing.OutBack } }
        Rectangle {
            x: 2; y: 5; width: parent.width - 4; height: parent.height - 2
            radius: 17; color: digital ? "#050C13" : "#AAB6C8"; opacity: 0.18
        }
        Rectangle {
            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
            height: 58; radius: 17
            color: digital ? "#132A3C" : "#FFFFFF"
            border.width: 1; border.color: feedbackToast.kind === "error" ? "#F3C3CA" : "#BFE8D8"
            Rectangle {
                width: 5; height: 34; radius: 3
                anchors.left: parent.left; anchors.leftMargin: 7; anchors.verticalCenter: parent.verticalCenter
                color: feedbackToast.kind === "error" ? "#E25567" : "#35B889"
            }
            Rectangle {
                x: 23; anchors.verticalCenter: parent.verticalCenter
                width: 34; height: 34; radius: 12
                color: feedbackToast.kind === "error" ? (digital ? "#3A2432" : "#FFF0F2") : (digital ? "#153D3B" : "#EAF9F3")
                Text {
                    anchors.centerIn: parent
                    text: feedbackToast.kind === "error" ? "!" : "✓"
                    color: feedbackToast.kind === "error" ? ManagerPalette.danger : ManagerPalette.success
                    font.pixelSize: 17; font.weight: Font.Bold
                }
            }
            Text {
                id: toastText
                anchors.left: parent.left; anchors.leftMargin: 72
                anchors.right: parent.right; anchors.rightMargin: 20
                anchors.verticalCenter: parent.verticalCenter
                text: feedbackToast.message; color: ink; font.pixelSize: 14; font.weight: Font.DemiBold
                textFormat: Text.PlainText
                elide: Text.ElideRight
            }
        }
        Timer { id: feedbackHideTimer; interval: 2200; onTriggered: feedbackToast.showing = false }
    }
    Connections {
        target: manager
        function onFeedback(kind, message) {
            feedbackToast.kind = kind
            feedbackToast.message = message
            feedbackToast.showing = true
            feedbackHideTimer.restart()
        }
    }

    ModelDialog {
        id: modelDialog
        models: manager.workbench.models
        onApplied: function(message) { manager.feedback("success", message) }
    }
    Studio {
        id: studio
        anchors.fill: parent
        onProjectsRequested: studio.openPage("projects")
        onDeleteProjectRequested: confirmDelete.open()
        onSettingsRequested: settings.open()
        onModelsRequested: modelDialog.open()
        onSvnRequested: svnDialog.open()
        onAddRequested: {
            if (manager.add()) {
                syncFields()
                directoryImport.open()
            }
        }
        onRunLogRequested: function(index) { manager.showRun(index); runDialog.showAndRaise() }
        onPublishLogRequested: function(index) { manager.showPublish(index); publishDialog.showAndRaise() }
    }

    // Project management uses the same rail, page header, navigation and model state as chat.
    Item {
        id: projectPage
        objectName: "projectPage"
        parent: studio.projectContainer
        anchors.fill: parent
        readonly property int rowHeight: studio.low ? 63 : height > 750 ? 78 : 72
        readonly property int optionWidth: width < 800 ? 56 : 72
        readonly property int toolsWidth: 190
        readonly property int nameWidth: Math.round(width * (width < 800 ? 0.293 : 0.312))
        readonly property color blue: digital ? "#70b4ff" : "#3166d9"
        readonly property color green: digital ? "#4ad4ae" : "#0c8968"
        readonly property color outline: digital ? line : "#e1e6ee"
        readonly property color tint: digital ? "#142e47" : "#f6f8fb"
        readonly property var profile: studio.profile

        component Caption: Text {
            font.pixelSize: 13
            color: ManagerPalette.softInk
            textFormat: Text.PlainText; elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        component ProjectAction: FlatTool {
            symbols: studio.symbols
            foreground: ManagerPalette.softInk
            implicitHeight: 34
        }
        component ProjectTool: ToolButton {
            id: control
            required property string hint
            implicitWidth: 33; implicitHeight: 33
            padding: 5; hoverEnabled: true
            Accessible.name: hint
            font.family: studio.symbols; font.pixelSize: 15
            palette.buttonText: ManagerPalette.ink
            palette.windowText: ManagerPalette.ink
            icon.width: 18; icon.height: 18; icon.color: ManagerPalette.ink
            opacity: enabled ? 1 : 0.42
            ToolTip.visible: hovered && !!hint
            ToolTip.delay: 460; ToolTip.text: hint
            background: Rectangle {
                radius: 8
                color: control.hovered || control.visualFocus ? ManagerPalette.hoverFill : "transparent"
            }
            HoverHandler { cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
        }
        component ProjectField: Field {
            id: field
            property int displayElide: Text.ElideRight
            readonly property bool abbreviate: !activeFocus && contentWidth > width - leftPadding - rightPadding
            Layout.fillWidth: true; Layout.minimumWidth: 60
            implicitHeight: studio.low ? 32 : 36
            color: abbreviate ? "transparent" : ManagerPalette.ink
            Caption {
                visible: field.abbreviate
                x: field.leftPadding; height: field.height
                width: Math.max(0, field.width - x - field.rightPadding)
                font: field.font; text: field.text
                color: ManagerPalette.ink; elide: field.displayElide
                ToolTip.visible: truncated && pathHover.hovered; ToolTip.text: text; ToolTip.delay: 500
                HoverHandler { id: pathHover }
            }
            background: Rectangle {
                radius: 9; color: surface
                border.color: parent.activeFocus ? projectPage.blue : projectPage.outline
            }
        }
        component ToggleColumn: Item {
            required property string title
            required property bool value
            property color tone: projectPage.blue
            signal toggled(bool checked)
            Layout.preferredWidth: projectPage.optionWidth; implicitHeight: 36
            SoftCheck {
                anchors.centerIn: parent
                width: 20; height: 32; checked: parent.value
                checkColor: parent.tone; checkText: digital ? ManagerPalette.bg : "white"
                Accessible.name: parent.title
                ToolTip.visible: hovered; ToolTip.text: parent.title; ToolTip.delay: 550
                onClicked: parent.toggled(checked)
            }
        }

        component ColumnHeading: Caption {
            font.pixelSize: 12; font.weight: Font.Medium
            color: ManagerPalette.softInk
            horizontalAlignment: Text.AlignHCenter
        }
        ColumnLayout {
            anchors.fill: parent; spacing: studio.low ? 8 : 13
            RowLayout {
                Layout.fillWidth: true; spacing: 9
                Text { text: "方案设置"; color: ink; font.pixelSize: 19; font.weight: Font.DemiBold }
                Rectangle {
                    visible: !!projectPage.profile.isDraft
                    implicitWidth: 42; implicitHeight: 22; radius: 7
                    color: digital ? "#3c352d" : "#fff3dd"
                    Caption {
                        anchors.centerIn: parent
                        text: "草稿"; font.pixelSize: 12; color: digital ? "#ffc371" : "#a55b09"
                    }
                }
                Caption {
                    objectName: "projectStatus"
                    text: manager.status === "就绪" ? "" : manager.status
                    Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.leftMargin: 5
                    color: muted; font.pixelSize: 12
                    ToolTip.visible: statusHover.hovered && truncated; ToolTip.text: text
                    HoverHandler { id: statusHover }
                }
                ProjectAction {
                    objectName: "projectSvn"; text: "SVN 设置"; glyph: "\uE8AB"
                    onClicked: svnDialog.open()
                }
                ActionButton {
                    objectName: "saveProfile"; text: "保存"
                    implicitWidth: 76; implicitHeight: 35
                    onClicked: { window.updateProfileFields(); manager.save() }
                }
                ActionButton {
                    objectName: "executeProfile"; text: "一键执行"; iconText: "▷"; primary: true
                    primaryColor: projectPage.blue; primaryText: digital ? ManagerPalette.bg : "white"
                    implicitHeight: 35; enabled: !manager.launchBusy
                    onClicked: { window.updateProfileFields(); manager.execute() }
                }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: studio.low ? 2 : 6
                spacing: 16
                ColumnLayout {
                    Layout.fillWidth: false
                    Layout.preferredWidth: Math.round(projectPage.width * 0.31)
                    spacing: 7
                    Caption { text: "方案名称" }
                    ProjectField {
                        id: profileName; objectName: "profileName"
                        placeholderText: "填写项目方案名称"
                        onEditingFinished: window.updateProfileFields()
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 7
                    Caption { text: "项目目录" }
                    ProjectField {
                        id: rootPath; objectName: "rootPath"
                        placeholderText: "选择项目总目录"
                        displayElide: Text.ElideMiddle
                        rightPadding: chooseRoot.width + 10
                        onEditingFinished: window.updateProfileFields()
                        ProjectAction {
                            id: chooseRoot
                            objectName: "chooseRoot"; text: "选择目录"; glyph: "\uE8B7"
                            foreground: projectPage.blue
                            anchors.right: parent.right; anchors.rightMargin: 3
                            anchors.verticalCenter: parent.verticalCenter; height: parent.height - 5
                            onClicked: {
                                var chosen = manager.chooseRoot()
                                if (chosen) {
                                    rootPath.text = chosen
                                    window.updateProfileFields()
                                    if (projectPage.profile.isDraft) directoryImport.open()
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: studio.low ? 8 : 18
                spacing: 8
                Text { text: "项目组件"; color: ink; font.pixelSize: 17; font.weight: Font.DemiBold }
                Rectangle {
                    implicitWidth: Math.max(24, componentCount.implicitWidth + 12); implicitHeight: 22
                    radius: 7; color: digital ? "#1b3959" : "#eaf1fe"
                    Caption {
                        id: componentCount; anchors.centerIn: parent
                        text: projectPage.profile.components.length; font.pixelSize: 12
                        color: projectPage.blue; font.weight: Font.DemiBold
                    }
                }
                Item { Layout.fillWidth: true }
                ProjectAction {
                    objectName: "openPackageFolder"; text: "打包目录"; glyph: "\uE8B7"
                    onClicked: manager.openPublishRoot()
                }
                ProjectAction {
                    objectName: "addProjectComponent"; text: "添加组件"; glyph: "\uE710"
                    foreground: projectPage.blue; onClicked: addComponentDialog.open()
                }
            }
            Item {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 90
                Rectangle {
                    id: componentTable
                    readonly property int headerHeight: studio.low ? 35 : 39
                    width: parent.width
                    height: Math.min(parent.height, Math.max(76, componentColumn.implicitHeight) + headerHeight + 2)
                    color: surface; radius: 12; border.color: projectPage.outline
                    Rectangle {
                        x: 1; y: 1; width: parent.width - 2; height: componentTable.headerHeight
                        radius: 11; color: projectPage.tint
                        Rectangle {
                            width: parent.width; height: 12; anchors.bottom: parent.bottom
                            color: parent.color
                        }
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 0
                            ColumnHeading {
                                text: "组件名称"; Layout.preferredWidth: projectPage.nameWidth
                                leftPadding: 32; horizontalAlignment: Text.AlignLeft
                            }
                            ColumnHeading { text: "开发工具"; Layout.fillWidth: true; horizontalAlignment: Text.AlignLeft }
                            ColumnHeading { text: "打开"; Layout.preferredWidth: projectPage.optionWidth }
                            ColumnHeading { text: "运行"; Layout.preferredWidth: projectPage.optionWidth }
                            ColumnHeading { text: "操作"; Layout.preferredWidth: projectPage.toolsWidth }
                        }
                    }
                    Caption {
                        visible: !projectPage.profile.components.length
                        anchors.centerIn: parent; anchors.verticalCenterOffset: componentTable.headerHeight / 2
                        text: "还没有组件，点击「添加组件」开始配置"
                    }
                    Flickable {
                        id: componentList; objectName: "projectComponents"
                        anchors.fill: parent; anchors.margins: 1; anchors.topMargin: componentTable.headerHeight + 1
                        contentWidth: width; contentHeight: componentColumn.implicitHeight
                        boundsBehavior: Flickable.StopAtBounds; clip: true
                        ScrollBar.vertical: ScrollBar { width: 6 }
                        ColumnLayout {
                            id: componentColumn
                            width: parent.width; spacing: 0
                            property bool reorderActive: false
                            property int reorderSource: -1
                            property int reorderTarget: -1
                            Repeater {
                                model: projectPage.profile.components
                                delegate: Rectangle {
                                    id: compCard
                                    required property var modelData
                                    required property int index
                                    objectName: "projectComponent" + index
                                    readonly property string runKey: projectPage.profile.id + "::" + index
                                    readonly property var publishState: manager.publishStates[runKey] || ({})
                                    readonly property var runState: manager.runStates[runKey] || ({})
                                    readonly property var initState: manager.initStates[runKey] || ({})
                                    readonly property bool initFailed: !!initState.status && initState.status.startsWith("初始化失败")
                                    readonly property bool runStarting: runState.phase === "starting"
                                    readonly property bool available: !runState.running && !publishState.running && !initState.running
                                    readonly property bool liveUrl: runState.phase === "running" && !!runState.url
                                    readonly property int step: projectPage.rowHeight
                                    property real dragOffset: 0
                                    function initialize() {
                                        let key = runKey
                                        let name = modelData.name
                                        manager.initializeComponent(index)
                                        if ((manager.initStates[key] || {}).running) initDialog.showFor(key, name)
                                    }
                                    property real reorderShift: {
                                        let from = componentColumn.reorderSource, to = componentColumn.reorderTarget
                                        if (!componentColumn.reorderActive || index === from) return 0
                                        if (from < index && index <= to) return -step
                                        if (to <= index && index < from) return step
                                        return 0
                                    }
                                    Layout.fillWidth: true; implicitHeight: step
                                    z: reorderDrag.active ? 20 : 0
                                    color: reorderDrag.active ? ManagerPalette.hoverFill :
                                           rowHover.hovered ? projectPage.tint : "transparent"
                                    radius: reorderDrag.active ? 9 : 0
                                    transform: Translate { y: reorderDrag.active ? compCard.dragOffset : compCard.reorderShift }
                                    Behavior on reorderShift { NumberAnimation { duration: 135; easing.type: Easing.OutCubic } }
                                    HoverHandler { id: rowHover }
                                    Rectangle { width: parent.width; height: 1; color: projectPage.outline }
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 0
                                        Item {
                                            objectName: "dragComponent" + compCard.index
                                            Layout.preferredWidth: 28; implicitHeight: 38
                                            Text {
                                                anchors.centerIn: parent; text: "\uE700"
                                                font.family: studio.symbols; font.pixelSize: 13
                                                color: muted; opacity: rowHover.hovered || reorderDrag.active ? 1 : 0.6
                                            }
                                            HoverHandler { cursorShape: reorderDrag.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor }
                                            DragHandler {
                                                id: reorderDrag; target: null
                                                xAxis.enabled: false
                                                yAxis.minimum: -index * compCard.step
                                                yAxis.maximum: (projectPage.profile.components.length - index - 1) * compCard.step
                                                onTranslationChanged: {
                                                    if (!active) return
                                                    compCard.dragOffset = translation.y
                                                    const offset = Math.round(compCard.dragOffset / compCard.step)
                                                    componentColumn.reorderTarget = Math.max(0, Math.min(projectPage.profile.components.length - 1, index + offset))
                                                }
                                                onActiveChanged: {
                                                    if (active) {
                                                        compCard.dragOffset = 0
                                                        componentColumn.reorderActive = true
                                                        componentColumn.reorderSource = index
                                                        componentColumn.reorderTarget = index
                                                    } else {
                                                        var targetIndex = componentColumn.reorderTarget
                                                        compCard.dragOffset = 0
                                                        componentColumn.reorderActive = false
                                                        componentColumn.reorderSource = -1
                                                        componentColumn.reorderTarget = -1
                                                        if (targetIndex !== index) manager.moveComponent(index, targetIndex)
                                                    }
                                                }
                                            }
                                        }
                                        ComponentMark { componentData: compCard.modelData; Layout.leftMargin: 4; Layout.rightMargin: 13 }
                                        ColumnLayout {
                                            Layout.fillWidth: false
                                            Layout.preferredWidth: projectPage.nameWidth - 28 - 4 - 34 - 13 - 12
                                            Layout.minimumWidth: 0; Layout.rightMargin: 12; spacing: 3
                                            RowLayout {
                                                spacing: 7; Layout.fillWidth: true
                                                Caption {
                                                    text: modelData.name || "未命名组件"
                                                    Layout.minimumWidth: 0
                                                    color: ink; font.pixelSize: 14; font.weight: Font.DemiBold
                                                }
                                                Rectangle {
                                                    visible: !compCard.available
                                                    width: 7; height: 7; radius: 4
                                                    color: runStarting || initState.running ? "#cd8926" :
                                                           publishState.running ? accent : ManagerPalette.success
                                                }
                                                Item { Layout.fillWidth: true }
                                            }
                                            Caption {
                                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                                font.pixelSize: 12
                                                text: publishState.running ? "正在打包" : initState.running ? "正在初始化依赖" :
                                                      runState.status || modelData.path || "未设置目录"
                                                ToolTip.visible: detailHover.hovered && truncated
                                                ToolTip.text: text; ToolTip.delay: 450
                                                HoverHandler { id: detailHover }
                                            }
                                        }
                                        ColumnLayout {
                                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 3
                                            Caption {
                                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                                text: modelData.app || "未配置"; color: ink
                                                ToolTip.visible: toolHover.hovered && truncated
                                                ToolTip.text: text; ToolTip.delay: 450
                                                HoverHandler { id: toolHover }
                                            }
                                            Caption {
                                                visible: !!modelData.hasPackage
                                                Layout.fillWidth: true; Layout.minimumWidth: 0; font.pixelSize: 12
                                                text: "Node " + (modelData.nodeVersionOverride || modelData.activeNodeVersion || "未配置")
                                            }
                                        }
                                        ProjectAction {
                                            objectName: "initializeComponentButton"
                                            visible: modelData.needsInit || !!initState.status
                                            enabled: !!initState.status || (!runState.running && !publishState.running)
                                            foreground: initFailed ? ManagerPalette.danger : muted
                                            text: initState.running ? "初始化中" : initFailed ? "初始化失败"
                                                : initState.status ? "初始化日志" : "初始化依赖"
                                            hint: initState.status || (modelData.nodeVersion ? "安装依赖 · Node " + modelData.nodeVersion : "运行 npm install 安装依赖")
                                            onClicked: {
                                                if (initState.status) initDialog.showFor(runKey, modelData.name)
                                                else compCard.initialize()
                                            }
                                        }
                                        ProjectAction {
                                            objectName: "componentURL" + compCard.index
                                            visible: compCard.liveUrl
                                            text: "访问"; glyph: "\uE8A7"
                                            hint: "在浏览器中打开 " + (runState.url || "")
                                            onClicked: manager.openRunUrl(runState.url)
                                        }
                                        ToggleColumn {
                                            objectName: "checkOpen" + compCard.index
                                            title: modelData.name + " · 一键执行时打开开发工具"
                                            value: !!modelData.open
                                            onToggled: function(checked) { manager.editComponent(compCard.index, "open", checked) }
                                        }
                                        ToggleColumn {
                                            objectName: "checkRun" + compCard.index
                                            title: modelData.name + " · 一键执行时运行"
                                            value: !!modelData.run; tone: projectPage.green
                                            onToggled: function(checked) { manager.editComponent(compCard.index, "run", checked) }
                                        }
                                        Item {
                                            Layout.preferredWidth: projectPage.toolsWidth; implicitHeight: 36
                                            Row {
                                                spacing: 2; anchors.centerIn: parent
                                                ProjectTool {
                                                    objectName: "startProjectComponent" + compCard.index
                                                    text: runState.running ? "\uE71A" : "\uE768"
                                                    hint: runState.running ? (runState.phase === "stopping" ? "正在停止" : "停止组件")
                                                        : initState.running ? "正在初始化依赖" : "启动组件"
                                                    palette.buttonText: runState.running ? ManagerPalette.danger : projectPage.green
                                                    enabled: runState.phase !== "stopping" && (!initState.running || runState.running)
                                                    onClicked: {
                                                        if (runState.running) manager.stopComponent(index)
                                                        else manager.startComponent(index)
                                                    }
                                                }
                                                ProjectTool {
                                                    objectName: "openProjectComponent" + compCard.index
                                                    icon.source: Qt.resolvedUrl("assets/icon-open-app.svg"); hint: "打开软件"
                                                    icon.color: projectPage.blue
                                                    onClicked: manager.openComponent(index)
                                                }
                                                ProjectTool {
                                                    objectName: "packProjectComponent" + compCard.index
                                                    icon.source: Qt.resolvedUrl("assets/icon-publish.svg")
                                                    icon.color: digital ? "#bdabff" : "#7553c6"
                                                    hint: publishState.running ? "查看打包进度" : initState.running ? "正在初始化依赖" : "打包发布"
                                                    enabled: !initState.running || publishState.running
                                                    visible: modelData.app !== "HBuilderX"
                                                    onClicked: studio.packageComponent(index)
                                                }
                                                Item { width: 33; height: 33; visible: modelData.app === "HBuilderX" }
                                                ProjectTool {
                                                    objectName: "configureProjectComponent" + compCard.index
                                                    icon.source: Qt.resolvedUrl("assets/icon-settings.svg")
                                                    icon.color: ManagerPalette.softInk
                                                    hint: "组件配置"; enabled: compCard.available
                                                    onClicked: componentConfig.openFor(index, modelData)
                                                }
                                                ProjectTool {
                                                    objectName: "moreProjectComponent" + compCard.index
                                                    text: "\uE712"; hint: "组件操作"
                                                    onClicked: componentMenu.popup()
                                                }
                                            }
                                        }
                                    }
                                    TapHandler {
                                        acceptedButtons: Qt.RightButton
                                        onTapped: componentMenu.popup()
                                    }
                                    Menu {
                                        id: componentMenu
                                        width: 160; padding: 4; spacing: 1
                                        MenuItem {
                                            height: 30; implicitHeight: 30; text: "组件配置"
                                            enabled: !runState.running && !publishState.running && !initState.running
                                            contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? surface2 : "transparent" }
                                            onTriggered: componentConfig.openFor(index, modelData)
                                        }
                                        background: Rectangle {
                                            radius: 12; color: surface; border.width: 1; border.color: line
                                        }
                                        MenuItem {
                                            height: visible ? 30 : 0; implicitHeight: height
                                            visible: !!modelData.hasPackage && !!initState.status && !initState.running
                                            enabled: !runState.running && !publishState.running
                                            text: "重新初始化依赖"
                                            contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? surface2 : "transparent" }
                                            onTriggered: compCard.initialize()
                                        }
                                        MenuItem {
                                            height: visible ? 30 : 0; implicitHeight: height; visible: !!runState.status
                                            text: runStarting ? "查看启动日志" : "查看运行日志"
                                            contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? surface2 : "transparent" }
                                            onTriggered: { manager.showRun(index); runDialog.showAndRaise() }
                                        }
                                        MenuItem {
                                            height: visible ? 30 : 0; implicitHeight: height; visible: modelData.app !== "HBuilderX"
                                            text: "浏览打包文件夹"
                                            contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? surface2 : "transparent" }
                                            onTriggered: manager.browsePublishFolder(index)
                                        }
                                        MenuItem {
                                            height: 30; implicitHeight: 30; text: "浏览项目文件夹"
                                            contentItem: Text { text: parent.text; color: ink; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? surface2 : "transparent" }
                                            onTriggered: manager.browseProjectFolder(index)
                                        }
                                        MenuItem {
                                            height: 30; implicitHeight: 30; text: "清除历史打包记录"
                                            contentItem: Text { text: parent.text; color: "#E25567"; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? (digital ? "#3B2530" : "#FFF1F3") : "transparent" }
                                            onTriggered: {
                                                window.clearPublishIndex = index
                                                window.clearPublishName = modelData.name
                                                confirmClearPublish.open()
                                            }
                                        }
                                        MenuItem {
                                            height: 30; implicitHeight: 30; text: "移除组件"
                                            enabled: !runState.running && !publishState.running && !initState.running
                                            contentItem: Text { text: parent.text; color: parent.enabled ? "#E25567" : muted; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; leftPadding: 8 }
                                            background: Rectangle { radius: 8; color: parent.highlighted ? (digital ? "#3B2530" : "#FFF1F3") : "transparent" }
                                            onTriggered: {
                                                removeComponentDialog.componentIndex = index
                                                removeComponentDialog.componentName = modelData.name
                                                removeComponentDialog.open()
                                            }
                                        }
                                    }
                                }
                            }
                        }
                        Rectangle {
                            width: parent.width; height: 2; radius: 1; z: 30
                            color: projectPage.blue
                            visible: componentColumn.reorderActive && componentColumn.reorderTarget >= 0
                            y: Math.max(1, Math.min(componentColumn.implicitHeight - 2,
                                 (componentColumn.reorderTarget + (componentColumn.reorderTarget > componentColumn.reorderSource ? 1 : 0)) * projectPage.rowHeight))
                        }
                    }
                }
            }
        }
    }

    function updateProfileFields() {
        if (profileName.text !== studio.profile.name || rootPath.text !== studio.profile.root)
            manager.editProfile(profileName.text, rootPath.text)
    }
    function syncFields() { profileName.text = manager.current.name; rootPath.text = manager.current.root }
    Component.onCompleted: syncFields()
    Connections { target: manager; function onCurrentChanged() { syncFields() } }
    Connections {
        target: manager
        function onMainWindowRequested() {
            window.showNormal()
            window.raise()
            window.requestActivate()
        }
    }
    Timer {
        interval: 180; running: true; repeat: false
        onTriggered: {
            window.showNormal()
            window.raise()
            window.requestActivate()
        }
    }

    Dialog {
        id: directoryImport; objectName: "directoryImportDialog"
        modal: true; width: 820; height: 620; padding: 0
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        closePolicy: Popup.NoAutoClose
        background: Rectangle { color: surface; radius: 22; border.width: 1; border.color: line }
        contentItem: Item {
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 22; spacing: 13
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        spacing: 3
                        Text { text: "导入目录组件"; color: ink; font.pixelSize: 22; font.weight: Font.Bold }
                        Text { text: "仅展开 Web 的下一层。选择组件并填写名称后，点击「保存项目」完成创建。"; color: muted; font.pixelSize: 12 }
                    }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        width: 92; height: 30; radius: 15; color: surface2
                        Text { anchors.centerIn: parent; text: manager.directoryCandidates.length + " 个目录"; color: accent; font.pixelSize: 12; font.weight: Font.DemiBold }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; height: 34; radius: 9; color: surface2
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                        Text { text: "导入"; color: muted; font.pixelSize: 11; Layout.preferredWidth: 46 }
                        Text { text: "目录层级"; color: muted; font.pixelSize: 11; Layout.fillWidth: true }
                        Text { text: "组件名称"; color: muted; font.pixelSize: 11; Layout.preferredWidth: 160 }
                        Text { text: "开发工具"; color: muted; font.pixelSize: 11; Layout.preferredWidth: 145 }
                    }
                }
                Flickable {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    contentWidth: width; contentHeight: candidateColumn.implicitHeight
                    ScrollBar.vertical: ScrollBar { }
                    ColumnLayout {
                        id: candidateColumn; width: parent.width; spacing: 6
                        Repeater {
                            id: candidateRepeater
                            model: manager.directoryCandidates
                            delegate: Rectangle {
                                id: candidateRow
                                required property var modelData
                                required property int index
                                property bool selected: includeCheck.checked
                                property string chosenName: importName.text
                                property string chosenApp: importApp.currentText
                                Layout.fillWidth: true; implicitHeight: 58; radius: 11
                                color: includeCheck.checked ? ManagerPalette.rail : surface
                                border.width: 1; border.color: line
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12; spacing: 10
                                    SoftCheck { id: includeCheck; text: ""; checked: !!modelData.selected; Layout.preferredWidth: 36 }
                                    Item {
                                        Layout.fillWidth: true; Layout.fillHeight: true
                                        Row {
                                            anchors.left: parent.left; anchors.leftMargin: modelData.depth * 18
                                            anchors.verticalCenter: parent.verticalCenter; spacing: 8
                                            Text { text: modelData.depth > 0 ? "└" : "▣"; color: modelData.known ? accent : muted; font.pixelSize: 13 }
                                            Column {
                                                spacing: 2
                                                Text { text: modelData.path; color: ink; font.pixelSize: 12; font.weight: modelData.known ? Font.DemiBold : Font.Normal; elide: Text.ElideMiddle; width: 260 }
                                                Text { text: modelData.known ? "已识别" : "其他目录"; color: modelData.known ? accent : muted; font.pixelSize: 10 }
                                            }
                                        }
                                    }
                                    Field { id: importName; text: modelData.name; enabled: includeCheck.checked; opacity: enabled ? 1 : 0.45; Layout.preferredWidth: 160 }
                                    ToolChoice { id: importApp; model: ["Visual Studio", "VS Code", "HBuilderX"]; currentIndex: Math.max(0, model.indexOf(modelData.app)); enabled: includeCheck.checked; opacity: enabled ? 1 : 0.45; Layout.preferredWidth: 145 }
                                }
                            }
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "其他顶级目录按整体导入。取消后不会新建项目。"; color: muted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    ActionButton { objectName: "cancelDirectory"; text: "取消新建"; onClicked: { directoryImport.close(); manager.cancelDraft() } }
                    ActionButton {
                        objectName: "saveDirectory"; text: "保存项目"; primary: true
                        onClicked: {
                            var items = []
                            for (var i = 0; i < candidateRepeater.count; ++i) {
                                var row = candidateRepeater.itemAt(i)
                                items.push({ selected: row.selected, path: row.modelData.path, name: row.chosenName,
                                    app: row.chosenApp, command: row.chosenApp === "VS Code" ? row.modelData.command : "",
                                    publishScript: row.modelData.publishScript })
                            }
                            if (manager.importComponents(items) && manager.save()) directoryImport.close()
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: addComponentDialog
        objectName: "addComponentDialog"
        modal: true; width: 500; height: 340; padding: 22
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        onOpened: {
            newComponentName.clear()
            newComponentPath.clear()
            newComponentCommand.clear()
            newComponentApp.currentIndex = 1
            newComponentCommand.text = "npm run dev"
            newComponentName.forceActiveFocus()
        }
        background: Rectangle { color: surface; radius: 20; border.width: 1; border.color: line }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "添加组件"; color: ink; font.pixelSize: 22; font.weight: Font.Bold }
            GridLayout {
                columns: 2; Layout.fillWidth: true; rowSpacing: 9; columnSpacing: 12
                Text { text: "组件名称"; color: muted }
                Field { id: newComponentName; objectName: "newComponentName"; Layout.fillWidth: true }
                Text { text: "组件路径"; color: muted }
                RowLayout {
                    Layout.fillWidth: true
                    Field { id: newComponentPath; objectName: "newComponentPath"; Layout.fillWidth: true; readOnly: true; placeholderText: "请选择组件目录" }
                    CompactIconButton {
                        iconSource: Qt.resolvedUrl("assets/icon-folder-open.svg"); tipText: "选择组件目录"
                        onClicked: {
                            var chosen = manager.chooseComponentDirectory()
                            if (chosen) {
                                var root = manager.current.root || ""
                                var normalized = chosen.replace(/\\/g, "/")
                                var base = root.replace(/\\/g, "/").replace(/\/$/, "")
                                newComponentPath.text = base && normalized.indexOf(base + "/") === 0 ? normalized.slice(base.length + 1) : chosen
                            }
                        }
                    }
                }
                Text { text: "开发工具"; color: muted }
                ToolChoice { id: newComponentApp; Layout.fillWidth: true; model: ["Visual Studio", "VS Code", "HBuilderX"]; onActivated: if (currentText === "VS Code") newComponentCommand.text = "npm run dev" }
                Text { text: "运行命令"; color: muted }
                Field { id: newComponentCommand; Layout.fillWidth: true; placeholderText: "可留空" }
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: addComponentDialog.close() }
                ActionButton {
                    text: "添加"; primary: true
                    enabled: newComponentName.text.trim().length > 0 && newComponentPath.text.trim().length > 0
                    onClicked: {
                        if (manager.addComponent(newComponentName.text.trim(), newComponentPath.text.trim(),
                                newComponentApp.currentText, newComponentCommand.text.trim())) addComponentDialog.close()
                    }
                }
            }
        }
    }

    Dialog {
        id: componentConfig
        objectName: "componentConfigDialog"
        modal: true; width: 570; height: 510; padding: 24
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        property int componentIndex: -1
        property bool hasPackage: false
        property string selectedVersion: ""
        property var versions: []
        function refreshVersions() {
            versions = visible && hasPackage ? manager.nodeCatalogSnapshot() : []
        }
        onVisibleChanged: refreshVersions()
        onHasPackageChanged: refreshVersions()
        Connections {
            target: manager
            function onNodeCatalogChanged() { componentConfig.refreshVersions() }
        }
        property var filteredVersions: {
            var query = nodeSearch.text.trim().toLowerCase()
            return versions.filter(function(item) { return !query || item.label.toLowerCase().indexOf(query) >= 0 || item.version.indexOf(query) >= 0 })
        }
        function openFor(componentIndex, data) {
            this.componentIndex = componentIndex
            configName.text = data.name
            configPath.text = data.path
            configCommand.text = data.command || ""
            configApp.currentIndex = Math.max(0, configApp.model.indexOf(data.app))
            hasPackage = !!data.hasPackage
            selectedVersion = data.nodeVersionOverride || ""
            nodeSearch.clear()
            open()
        }
        background: Rectangle { color: surface; radius: 20; border.width: 1; border.color: line }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "组件配置"; color: ink; font.pixelSize: 22; font.weight: Font.Bold }
            GridLayout {
                columns: 2; Layout.fillWidth: true; rowSpacing: 12; columnSpacing: 14
                Text { text: "名称"; color: muted }
                Field { id: configName; Layout.fillWidth: true }
                Text { text: "项目目录"; color: muted }
                RowLayout {
                    Layout.fillWidth: true
                    Field { id: configPath; Layout.fillWidth: true; readOnly: true }
                    CompactIconButton {
                        iconSource: Qt.resolvedUrl("assets/icon-folder-open.svg"); tipText: "选择组件目录"
                        onClicked: {
                            var chosen = manager.chooseComponentDirectory()
                            if (chosen) { configPath.text = chosen; componentConfig.hasPackage = manager.componentHasPackage(chosen) }
                        }
                    }
                }
                Text { text: "开发工具"; color: muted }
                ToolChoice { id: configApp; Layout.fillWidth: true; model: ["Visual Studio", "VS Code", "HBuilderX"]; onActivated: if (currentText === "VS Code" && !configCommand.text.trim()) configCommand.text = "npm run dev" }
                Text { text: "启动命令"; color: muted }
                Field { id: configCommand; Layout.fillWidth: true; placeholderText: "可留空" }
                Text { text: "Node 版本"; color: muted; visible: componentConfig.hasPackage }
                ColumnLayout {
                    Layout.fillWidth: true; visible: componentConfig.hasPackage; spacing: 6
                    Button {
                        Layout.fillWidth: true; implicitHeight: 36
                        text: (componentConfig.selectedVersion || "遵循项目要求") + "  ▾"
                        onClicked: nodePopup.open()
                        contentItem: Text { text: parent.text; color: ink; verticalAlignment: Text.AlignVCenter; leftPadding: 10 }
                        background: Rectangle { color: surface2; radius: 10; border.color: line }
                        Popup {
                            id: nodePopup; y: -height - 4; width: parent.width; height: 270; padding: 8
                            background: Rectangle { color: surface; radius: 12; border.color: line }
                            contentItem: ColumnLayout {
                                spacing: 6
                                Field { id: nodeSearch; Layout.fillWidth: true; placeholderText: "搜索版本，例如 18.20" }
                                ItemDelegate {
                                    Layout.fillWidth: true; implicitHeight: 32
                                    text: "遵循项目要求"
                                    contentItem: Text { text: parent.text; color: ink; verticalAlignment: Text.AlignVCenter }
                                    onClicked: { componentConfig.selectedVersion = ""; nodePopup.close() }
                                }
                                ListView {
                                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                                    model: componentConfig.filteredVersions
                                    delegate: ItemDelegate {
                                        required property var modelData
                                        width: ListView.view.width; height: 32
                                        text: modelData.label
                                        contentItem: Text { text: parent.text; color: ink; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                                        onClicked: { componentConfig.selectedVersion = modelData.version; nodePopup.close() }
                                    }
                                }
                                Text { visible: componentConfig.filteredVersions.length === 0; text: "没有匹配的版本"; color: muted; font.pixelSize: 12 }
                            }
                        }
                    }
                    Text { text: "保存后自动下载缺失版本，可在日志中查看进度。"; color: muted; font.pixelSize: 11; wrapMode: Text.Wrap; Layout.fillWidth: true }
                }
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: componentConfig.close() }
                ActionButton {
                    text: "保存"; primary: true
                    enabled: !!configName.text.trim() && !!configPath.text.trim()
                    onClicked: {
                        var i = componentConfig.componentIndex
                        var key = manager.current.id + "::" + i
                        var name = configName.text.trim()
                        if (manager.saveComponentConfig(i, name, configPath.text, configApp.currentText, configCommand.text, componentConfig.hasPackage ? componentConfig.selectedVersion : "")) {
                            componentConfig.close()
                            if ((manager.initStates[key] || {}).running) initDialog.showFor(key, name)
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: removeComponentDialog
        objectName: "removeComponentDialog"
        property int componentIndex: -1
        property string componentName: ""
        modal: true; width: 440; height: 190; padding: 22
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        background: Rectangle { color: surface; radius: 20; border.width: 1; border.color: line }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "移除组件？"; color: ink; font.pixelSize: 22; font.weight: Font.Bold }
            Text {
                text: removeComponentDialog.componentName
                textFormat: Text.PlainText; color: ink; font.pixelSize: 14; elide: Text.ElideRight; Layout.fillWidth: true
            }
            Text { text: "仅移除方案中的组件配置，保留项目文件和发布产物。"; color: muted; font.pixelSize: 13; wrapMode: Text.Wrap; Layout.fillWidth: true }
            Item { Layout.fillHeight: true }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: removeComponentDialog.close() }
                ActionButton {
                    text: "确认移除"; danger: true
                    onClicked: {
                        if (manager.removeComponent(removeComponentDialog.componentIndex)) removeComponentDialog.close()
                    }
                }
            }
        }
    }

    Dialog {
        id: confirmDelete; objectName: "confirmDeleteDialog"; modal: true; width: 430; height: 250; padding: 0
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        background: Rectangle { color: surface; radius: 20; border.width: 1; border.color: line }
        contentItem: Item {
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 24; spacing: 14
                RowLayout {
                    spacing: 13
                    Rectangle {
                        width: 46; height: 46; radius: 14; color: digital ? "#3A2432" : "#FFF0F2"
                        Text { anchors.centerIn: parent; text: "!"; color: "#E25567"; font.pixelSize: 23; font.weight: Font.Bold }
                    }
                    ColumnLayout {
                        spacing: 3
                        Text { text: "删除当前方案？"; color: ink; font.pixelSize: 20; font.weight: Font.Bold }
                        Text { text: manager.current.name; color: muted; font.pixelSize: 12; elide: Text.ElideRight; Layout.maximumWidth: 290 }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: line }
                Text { text: "方案配置将从列表中移除。已有项目文件和发布产物不会被删除。"; color: muted; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                Item { Layout.fillHeight: true }
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "取消"; onClicked: confirmDelete.close() }
                    ActionButton { text: "确认删除"; danger: true; onClicked: { manager.deleteCurrent(); confirmDelete.close() } }
                }
            }
        }
    }
    Dialog {
        id: confirmClearPublish; objectName: "confirmClearPublishDialog"
        modal: true; width: 440; height: 260; padding: 0
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        background: Rectangle { color: surface; radius: 20; border.width: 1; border.color: line }
        contentItem: Item {
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 24; spacing: 14
                RowLayout {
                    spacing: 13
                    Rectangle {
                        width: 46; height: 46; radius: 14; color: digital ? "#3A2432" : "#FFF0F2"
                        Text { anchors.centerIn: parent; text: "!"; color: "#E25567"; font.pixelSize: 23; font.weight: Font.Bold }
                    }
                    ColumnLayout {
                        spacing: 3
                        Text { text: "清除历史打包记录？"; color: ink; font.pixelSize: 20; font.weight: Font.Bold }
                        Text { text: window.clearPublishName; color: muted; font.pixelSize: 12; elide: Text.ElideRight; Layout.maximumWidth: 290 }
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: line }
                Text {
                    text: "将删除该组件以前的打包记录，只保留最新一次。删除后无法恢复。"
                    color: muted; font.pixelSize: 13; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
                Item { Layout.fillHeight: true }
                RowLayout {
                    Layout.fillWidth: true; spacing: 10
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "取消"; onClicked: confirmClearPublish.close() }
                    ActionButton {
                        text: "确认清除"; danger: true
                        onClicked: {
                            if (window.clearPublishIndex >= 0) manager.clearPublishHistory(window.clearPublishIndex)
                            confirmClearPublish.close()
                            window.clearPublishIndex = -1
                        }
                    }
                }
            }
        }
    }
    Dialog {
        id: settings; objectName: "settingsDialog"; modal: true; width: 590; height: 560; padding: 0
        parent: Overlay.overlay; anchors.centerIn: parent; header: null
        onOpened: {
            drinkEnabled.checked = manager.drinkReminderEnabled
            drinkMinutes.value = manager.drinkInterval
            standEnabled.checked = manager.standReminderEnabled
            standMinutes.value = manager.standInterval
        }
        background: Rectangle { color: surface; radius: 22; border.width: 1; border.color: line }
        contentItem: Item {
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 24; spacing: 14
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        spacing: 3
                        Text { text: "设置"; color: ink; font.pixelSize: 23; font.weight: Font.Bold }
                        Text { text: "外观、桌面宠物和健康提醒"; color: muted; font.pixelSize: 12 }
                    }
                    Item { Layout.fillWidth: true }
                    ActionButton { objectName: "settingsTools"; text: "开发工具"; onClicked: ideDialog.open() }
                    ActionButton {
                        objectName: "settingsModels"; text: "AI 模型"
                        enabled: !manager.workbench.busy
                        onClicked: { settings.close(); modelDialog.open() }
                    }
                    Button {
                        width: 34; height: 34
                        contentItem: Text { text: "×"; color: muted; font.pixelSize: 22; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        background: Rectangle { radius: 10; color: parent.hovered ? surface2 : "transparent" }
                        onClicked: settings.close()
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 102; radius: 15; color: surface2
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 16; spacing: 12
                        ColumnLayout {
                            spacing: 5
                            Text { text: "界面皮肤"; color: ink; font.pixelSize: 15; font.weight: Font.DemiBold }
                            Text { text: "切换后立即生效"; color: muted; font.pixelSize: 12 }
                        }
                        Item { Layout.fillWidth: true }
                        ActionButton { text: "白色"; primary: manager.theme === "白色"; onClicked: manager.setTheme("白色") }
                        ActionButton { text: "数码宝贝"; primary: manager.theme === "数码宝贝"; onClicked: manager.setTheme("数码宝贝") }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; implicitHeight: 76; radius: 15; color: surface2
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 16
                        ColumnLayout {
                            spacing: 4
                            Text { text: "小鲸娘桌面宠物"; color: ink; font.pixelSize: 15; font.weight: Font.DemiBold }
                            Text { text: "独立显示，主界面最小化后仍会陪伴"; color: muted; font.pixelSize: 12 }
                        }
                        Item { Layout.fillWidth: true }
                        SoftCheck { text: "显示"; checked: manager.petEnabled; onClicked: manager.setPetEnabled(checked) }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 15; color: surface2
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 16; spacing: 9
                        Text { text: "健康提醒"; color: ink; font.pixelSize: 15; font.weight: Font.DemiBold }
                        RowLayout {
                            Layout.fillWidth: true
                            SoftCheck { id: drinkEnabled; text: "喝水提醒" }
                            Item { Layout.fillWidth: true }
                            Text { text: "间隔（分钟）"; color: muted; font.pixelSize: 12 }
                            IntervalSpin { id: drinkMinutes; enabled: drinkEnabled.checked; opacity: enabled ? 1 : 0.45 }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            SoftCheck { id: standEnabled; text: "站立提醒" }
                            Item { Layout.fillWidth: true }
                            Text { text: "间隔（分钟）"; color: muted; font.pixelSize: 12 }
                            IntervalSpin { id: standMinutes; enabled: standEnabled.checked; opacity: enabled ? 1 : 0.45; value: 60 }
                        }
                        Text { text: "提醒时小鲸娘会从屏幕边缘出现，并播放喝水或伸展动作。"; color: muted; font.pixelSize: 11; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: "设置会自动保留到下次启动"; color: muted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: "取消"; onClicked: settings.close() }
                    ActionButton { text: "保存设置"; primary: true; onClicked: { manager.setReminderSettings(drinkEnabled.checked, drinkMinutes.value, standEnabled.checked, standMinutes.value); settings.close() } }
                }
            }
        }
    }
    Dialog {
        id: ideDialog; objectName: "ideDialog"; modal: true; width: Math.min(window.width - 48, 780)
        height: 420; padding: 24; header: null
        parent: Overlay.overlay; anchors.centerIn: parent
        property string pending: ""
        property string errorText: ""
        onAboutToShow: {
            errorText = ""
            for (let i = 0; i < tools.count; ++i) {
                const row = tools.itemAt(i)
                row.path = manager.idePath(row.modelData)
            }
        }
        Connections {
            target: manager
            function onIdeDetected(app, path) {
                if (app !== ideDialog.pending) return
                ideDialog.pending = ""
                if (!path) {
                    ideDialog.errorText = "未检测到 " + app + "，请手动选择程序文件"
                    return
                }
                for (let i = 0; i < tools.count; ++i)
                    if (tools.itemAt(i).modelData === app) tools.itemAt(i).path = path
            }
        }
        background: Rectangle { color: surface; radius: 20; border.color: line }
        contentItem: ColumnLayout {
            spacing: 10
            Text { text: "开发工具路径"; color: ink; font.pixelSize: 21; font.weight: Font.Bold }
            Text { text: "所有方案共用。可粘贴程序路径或选择文件，清空并保存后恢复自动查找。"; color: muted; font.pixelSize: 13 }
            Repeater {
                id: tools
                model: ["Visual Studio", "VS Code", "HBuilderX"]
                delegate: ColumnLayout {
                    required property string modelData
                    required property int index
                    property alias path: entry.text
                    Layout.fillWidth: true; spacing: 5
                    Text { text: modelData; color: ink; font.pixelSize: 14; font.weight: Font.DemiBold }
                    RowLayout {
                        Layout.fillWidth: true
                        Field {
                            id: entry; objectName: "idePath" + index
                            Layout.fillWidth: true; Layout.minimumWidth: 80; Layout.preferredWidth: 300; Layout.preferredHeight: 38
                            enabled: ideDialog.pending !== modelData
                            placeholderText: "自动查找 " + ["devenv.exe", "Code.exe", "HBuilderX.exe"][index]
                            onTextChanged: ideDialog.errorText = ""
                        }
                        ActionButton {
                            text: "选择文件"; enabled: entry.enabled
                            onClicked: {
                                const file = manager.chooseIde(modelData)
                                if (file) entry.text = file
                            }
                        }
                        ActionButton {
                            text: ideDialog.pending === modelData ? "检测中…" : "自动检测"
                            enabled: !ideDialog.pending
                            onClicked: {
                                ideDialog.errorText = ""
                                ideDialog.pending = modelData
                                manager.detectIde(modelData)
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { Layout.fillWidth: true; text: ideDialog.errorText; color: "#d63c51"; wrapMode: Text.Wrap; font.pixelSize: 12 }
                ActionButton { text: "取消"; onClicked: ideDialog.close() }
                ActionButton {
                    objectName: "saveIdePaths"; text: "保存路径"; primary: true; enabled: !ideDialog.pending
                    onClicked: {
                        let values = {}
                        for (let i = 0; i < tools.count; ++i) {
                            const row = tools.itemAt(i)
                            values[row.modelData] = row.path
                        }
                        ideDialog.errorText = manager.saveIdePaths(values)
                        if (!ideDialog.errorText) ideDialog.close()
                    }
                }
            }
        }
    }
    Window {
        id: initDialog
        objectName: "initDialog"
        title: "初始化依赖"
        width: 700; height: 465; minimumWidth: 510; minimumHeight: 340
        visible: false; color: bg; transientParent: window
        property string jobKey: ""
        property string componentName: ""
        property string componentPath: ""
        property var job: manager.initStates[jobKey] || ({})
        property bool currentComponent: {
            var components = manager.current.components || []
            var component = components[Number(jobKey.split("::").pop())]
            return jobKey.startsWith(manager.current.id + "::") && !!component
                && component.name === componentName && component.path === componentPath
        }
        function showFor(key, name) {
            jobKey = key
            componentName = name
            var component = (manager.current.components || [])[Number(key.split("::").pop())]
            componentPath = component ? component.path : ""
            showNormal()
            raise()
            requestActivate()
        }
        onClosing: function(close) { close.accepted = false; hide() }
        Rectangle {
            anchors.fill: parent; anchors.margins: 12; radius: 18; color: surface; border.width: 1; border.color: line
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 12
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: initDialog.componentName; textFormat: Text.PlainText
                        color: ink; font.pixelSize: 21; font.weight: Font.Bold; elide: Text.ElideRight
                    }
                    BusyIndicator { running: !!initDialog.job.running; visible: running; implicitWidth: 32; implicitHeight: 32 }
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap; textFormat: Text.PlainText
                    text: initDialog.job.status || ""; color: text.startsWith("初始化失败") ? "#E25567" : muted; font.pixelSize: 13
                }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    TextArea {
                        text: initDialog.job.log || ""
                        placeholderText: initDialog.job.running ? "正在等待命令输出…" : ""
                        readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText
                        color: ink; font.family: "Consolas"; font.pixelSize: 12; wrapMode: TextEdit.WrapAnywhere
                        padding: 12
                        background: Rectangle { color: surface2; radius: 12; border.width: 1; border.color: line }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        visible: !initDialog.job.running && !initDialog.currentComponent
                        text: "切回对应方案后可重试"; color: muted
                    }
                    Item { Layout.fillWidth: true }
                    ActionButton {
                        visible: !initDialog.job.running
                        enabled: initDialog.currentComponent
                        text: "修复并重试"; primary: true
                        onClicked: manager.retryComponentInitialization(Number(initDialog.jobKey.split("::").pop()))
                    }
                    ActionButton {
                        text: initDialog.job.running ? "隐藏到后台" : "关闭"
                        onClicked: initDialog.hide()
                    }
                }
            }
        }
    }

    Window {
        id: runDialog
        title: "组件运行"
        width: 800; height: 540; minimumWidth: 680; minimumHeight: 440
        visible: false; color: bg; transientParent: window
        property var job: manager.runView
        property int clockTick: 0
        property real sweepPosition: 0
        property bool starting: job.phase === "starting"
        property color stateColor: starting ? "#F3A83B" : "#35B889"
        function elapsedSeconds() {
            clockTick
            if (!runDialog.job.startedMs) return 0
            var end = runDialog.job.running ? Date.now() : (runDialog.job.finishedMs || Date.now())
            return Math.max(0, Math.floor((end - runDialog.job.startedMs) / 1000))
        }
        function showAndRaise() { showNormal(); raise(); requestActivate() }
        onClosing: function(close) { close.accepted = false; hide() }
        Rectangle {
            anchors.fill: parent; anchors.margins: 12; radius: 18; color: surface; border.width: 1; border.color: line
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 13
                RowLayout {
                    Layout.fillWidth: true
                    Rectangle {
                        width: 42; height: 42; radius: 13
                        color: runDialog.job.running ? (runDialog.starting ? (digital ? "#3B2D19" : "#FFF4DE") : (digital ? "#163B31" : "#EAF9F1")) : surface2
                        Text { anchors.centerIn: parent; text: runDialog.job.running ? (runDialog.starting ? "···" : "▶") : "■"; color: runDialog.stateColor; font.pixelSize: 17; font.weight: Font.Bold }
                    }
                    ColumnLayout {
                        spacing: 3
                        Text { text: runDialog.job.running ? (runDialog.starting ? "组件启动中" : "组件正在运行") : "运行任务已结束"; color: ink; font.pixelSize: 21; font.weight: Font.Bold }
                        Text { text: runDialog.job.profileName + " · " + runDialog.job.componentName + "  ·  " + runDialog.job.status; color: muted; font.pixelSize: 12; Layout.maximumWidth: 520; elide: Text.ElideMiddle }
                    }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        width: 86; height: 34; radius: 17; color: surface2; border.width: 1; border.color: runDialog.job.running ? runDialog.stateColor : line
                        Text { anchors.centerIn: parent; text: Math.floor(runDialog.elapsedSeconds() / 60) + ":" + ("0" + runDialog.elapsedSeconds() % 60).slice(-2); color: runDialog.stateColor; font.pixelSize: 14; font.family: "Consolas"; font.weight: Font.Bold }
                    }
                }
                Rectangle {
                    Layout.fillWidth: true; height: 8; radius: 4
                    color: digital ? "#183027" : "#E5F5EC"
                    Rectangle {
                        height: parent.height; radius: 4; color: runDialog.stateColor
                        width: runDialog.job.running && runDialog.starting ? parent.width * 0.34 : parent.width
                        x: runDialog.job.running && runDialog.starting ? runDialog.sweepPosition * (parent.width - width) : 0
                        Behavior on width { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                    }
                    NumberAnimation { id: runSweep; target: runDialog; property: "sweepPosition"; from: 0; to: 1; duration: 1150; loops: Animation.Infinite; running: runDialog.job.running && runDialog.starting; easing.type: Easing.InOutSine }
                }
                Rectangle {
                    Layout.fillWidth: true; height: 46; radius: 11; color: surface2; border.width: 1; border.color: line
                    Text { anchors.fill: parent; anchors.margins: 11; text: runDialog.job.command; color: muted; font.family: "Consolas"; font.pixelSize: 12; verticalAlignment: Text.AlignVCenter; elide: Text.ElideMiddle }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 12; color: digital ? "#091A29" : "#F7F8FC"; border.width: 1; border.color: line
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 1; spacing: 0
                        Rectangle {
                            Layout.fillWidth: true; height: 32; color: surface2; radius: 11
                            Text { anchors.left: parent.left; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: "CMD 实时日志"; color: muted; font.pixelSize: 12; font.weight: Font.DemiBold }
                        }
                        ScrollView { Layout.fillWidth: true; Layout.fillHeight: true; TextArea { text: runDialog.job.log; readOnly: true; color: ink; font.family: "Consolas"; font.pixelSize: 12; wrapMode: TextEdit.WrapAnywhere; leftPadding: 12; rightPadding: 12; background: Rectangle { color: "transparent" } } }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: runDialog.job.running ? "隐藏后组件会继续在后台运行" : "运行日志已保留"; color: muted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: runDialog.job.status === "正在停止…" ? "正在停止…" : "停止运行"; danger: true; visible: runDialog.job.running; enabled: runDialog.job.status !== "正在停止…"; onClicked: manager.stopRun() }
                    ActionButton { text: runDialog.job.running ? "隐藏到后台" : "关闭"; onClicked: runDialog.hide() }
                }
            }
        }
    }
    Timer { interval: 1000; repeat: true; running: runDialog.job.running; onTriggered: runDialog.clockTick++ }
    Connections { target: manager; function onRunStarted() { runDialog.showAndRaise() } }

    Window {
        id: publishDialog
        title: "打包发布"
        width: 800; height: 540; minimumWidth: 680; minimumHeight: 440
        visible: false; color: bg; transientParent: window
        property var job: manager.publishView
        property int clockTick: 0
        function elapsedSeconds() {
            clockTick
            if (!publishDialog.job.startedMs) return 0
            var end = publishDialog.job.running ? Date.now() : (publishDialog.job.finishedMs || Date.now())
            return Math.max(0, Math.floor((end - publishDialog.job.startedMs) / 1000))
        }
        function showAndRaise() { showNormal(); raise(); requestActivate() }
        onClosing: function(close) {
            close.accepted = false
            hide()
        }
        Rectangle {
            anchors.fill: parent; anchors.margins: 12; radius: 18; color: surface; border.width: 1; border.color: line
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 13
                RowLayout {
                    Layout.fillWidth: true
                    ColumnLayout {
                        spacing: 3
                        Text { text: publishDialog.job.running ? "正在打包发布" : "发布任务已结束"; color: ink; font.pixelSize: 21; font.weight: Font.Bold }
                        Text { text: publishDialog.job.profileName + " · " + publishDialog.job.componentName + "  ·  " + publishDialog.job.status; color: muted; font.pixelSize: 12; Layout.maximumWidth: 570; elide: Text.ElideMiddle }
                    }
                    Item { Layout.fillWidth: true }
                    Rectangle {
                        width: 86; height: 34; radius: 17; color: surface2; border.width: 1; border.color: line
                        Text { anchors.centerIn: parent; text: Math.floor(publishDialog.elapsedSeconds() / 60) + ":" + ("0" + publishDialog.elapsedSeconds() % 60).slice(-2); color: publishDialog.job.running ? accent : "#35B889"; font.pixelSize: 14; font.family: "Consolas"; font.weight: Font.Bold }
                    }
                }
                PublishProgress { running: publishDialog.job.running; Layout.fillWidth: true }
                Rectangle {
                    Layout.fillWidth: true; Layout.fillHeight: true; radius: 12; color: digital ? "#091A29" : "#F7F8FC"; border.width: 1; border.color: line
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 1; spacing: 0
                        Rectangle {
                            Layout.fillWidth: true; height: 32; color: surface2; radius: 11
                            Text { anchors.left: parent.left; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; text: "构建日志"; color: muted; font.pixelSize: 12; font.weight: Font.DemiBold }
                        }
                        ScrollView { Layout.fillWidth: true; Layout.fillHeight: true; TextArea { text: publishDialog.job.log; readOnly: true; color: ink; font.family: "Consolas"; font.pixelSize: 12; wrapMode: TextEdit.WrapAnywhere; leftPadding: 12; rightPadding: 12; background: Rectangle { color: "transparent" } } }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Text { text: publishDialog.job.running ? "可隐藏窗口，打包任务会继续在后台运行" : "发布日志已保留"; color: muted; font.pixelSize: 11 }
                    Item { Layout.fillWidth: true }
                    ActionButton { text: publishDialog.job.status.startsWith("正在取消发布") ? "正在取消…" : "取消发布"; danger: true; visible: publishDialog.job.running; enabled: !publishDialog.job.status.startsWith("正在取消发布"); onClicked: manager.cancelPublish() }
                    ActionButton { text: publishDialog.job.running ? "隐藏到后台" : "关闭"; onClicked: publishDialog.hide() }
                }
            }
        }
    }
    Timer { interval: 1000; repeat: true; running: publishDialog.job.running; onTriggered: publishDialog.clockTick++ }
    Connections { target: manager; function onPublishingChanged() { if (manager.publishView.running) publishDialog.showAndRaise() } }

    Dialog {
        id: svnDialog; objectName: "svnDialog"; title: manager.current.name + " · SVN 设置"; modal: true
        width: 640; height: 410; anchors.centerIn: parent
        onOpened: {
            svnPath.text = manager.svnConfig.path
            svnEnabled.checked = manager.svnConfig.enabled
            svnAuto.checked = manager.svnConfig.autoUpdate
        }
        background: Rectangle { color: surface; radius: 16; border.color: line }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "此方案的 SVN 工作副本"; color: ink; font.pixelSize: 18; font.weight: Font.DemiBold }
            Field { id: svnPath; Layout.fillWidth: true; placeholderText: "SVN 工作副本目录（默认总目录）" }
            Text { text: manager.svnConfig.url || "尚未找到 SVN 仓库地址"; color: muted; font.pixelSize: 12; Layout.fillWidth: true; elide: Text.ElideMiddle }
            RowLayout {
                SoftCheck { id: svnEnabled; text: "启用 SVN" }
                SoftCheck { id: svnAuto; text: "每天首次打开自动更新" }
            }
            Text { text: "更新由 TortoiseSVN 执行；发生冲突时请在其窗口中处理。"; color: muted; font.pixelSize: 12 }
            RowLayout {
                ActionButton { text: "查看改动"; onClicked: manager.svnBrowse("repostatus") }
                ActionButton { text: "提交历史"; onClicked: manager.svnBrowse("log") }
                ActionButton { text: "仓库浏览器"; onClicked: manager.svnBrowse("repobrowser") }
            }
            Item { Layout.fillHeight: true }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { text: "保存设置"; onClicked: manager.setSvnConfig(svnPath.text, svnEnabled.checked, svnAuto.checked) }
                ActionButton { text: "立即更新"; onClicked: { manager.setSvnConfig(svnPath.text, svnEnabled.checked, svnAuto.checked); manager.updateSvn(); svnDialog.close() } }
                ActionButton { text: "提交代码"; primary: true; onClicked: { manager.setSvnConfig(svnPath.text, svnEnabled.checked, svnAuto.checked); svnDialog.close(); commitDialog.open() } }
            }
        }
    }
    Dialog {
        id: commitDialog; objectName: "commitDialog"; title: "SVN 提交"; modal: true
        width: 600; height: 440; anchors.centerIn: parent
        onOpened: commitMessage.text = manager.svnCommitMessage(commitComponent.currentIndex)
        background: Rectangle { color: surface; radius: 16; border.color: line }
        contentItem: ColumnLayout {
            spacing: 12
            Text { text: "选择要提交的端"; color: ink; font.pixelSize: 17; font.weight: Font.DemiBold }
            ToolChoice {
                id: commitComponent; objectName: "commitComponent"; Layout.preferredWidth: 220
                model: manager.current.components.map(function(c) { return c.name })
                onActivated: commitMessage.text = manager.svnCommitMessage(currentIndex)
            }
            Text { text: "从该端 AGENTS.md 的最新记录生成建议日志，可在提交前修改。"; color: muted; font.pixelSize: 12 }
            TextArea {
                id: commitMessage; objectName: "commitMessage"; Layout.fillWidth: true; Layout.fillHeight: true
                color: ink; wrapMode: TextEdit.Wrap
                background: Rectangle { color: surface2; radius: 10; border.width: 1; border.color: line }
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: commitDialog.close() }
                ActionButton { text: "打开提交窗口"; primary: true; onClicked: { manager.svnCommit(commitComponent.currentIndex, commitMessage.text); commitDialog.close() } }
            }
        }
    }
    Rectangle {
        anchors.fill: parent; z: 20; visible: manager.svnBusy || manager.launchBusy
        color: digital ? "#B3071422" : "#AAFFFFFF"
        MouseArea { anchors.fill: parent }
        Rectangle {
            anchors.centerIn: parent; width: 440; height: 170
            radius: 20; color: surface; border.width: 1; border.color: line
            ColumnLayout {
                anchors.centerIn: parent; spacing: 12
                BusyIndicator { running: true; Layout.alignment: Qt.AlignHCenter; palette.highlight: accent }
                Text { text: manager.svnBusy ? "正在等待 SVN 操作" : "正在启动开发工具"; color: ink; font.pixelSize: 17; font.weight: Font.DemiBold; Layout.alignment: Qt.AlignHCenter }
                Text { text: manager.svnBusy ? "请在 TortoiseSVN 窗口查看进度和冲突" : "开发工具启动后即可继续操作"; color: muted; font.pixelSize: 12; Layout.alignment: Qt.AlignHCenter }
            }
        }
    }
}
