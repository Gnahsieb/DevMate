import QtQuick
import QtQuick.Controls
import QtQuick.Window

Window {
    id: petWindow
    width: collapsed ? (talking ? 280 : (peekVisible ? 152 : 70)) : 280
    height: collapsed && !talking ? (peekVisible ? 180 : 100) : Math.ceil(petImage.y + petImage.height + 12)
    visible: manager.petEnabled && startupReady
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    title: "小鲸娘"

    property bool collapsed: false
    property bool peekVisible: false
    property bool startupReady: false
    property int dockSide: 0
    property string pose: "idle"
    property string phrase: "今天也一起把项目照顾好吧~"
    property bool talking: true
    property real pressScreenX: 0
    property real pressScreenY: 0
    property int pressWindowX: 0
    property int pressWindowY: 0
    property bool moved: false
    property color surface: manager.theme === "数码宝贝" ? "#10243A" : "#FFFFFF"
    property color ink: manager.theme === "数码宝贝" ? "#E9F7FF" : "#182033"
    property color line: manager.theme === "数码宝贝" ? "#28536B" : "#E4E9F2"

    function sourceForPose() {
        if (collapsed) return (peekVisible || talking) ? "assets/whale-peek.png" : "assets/whale-hidden.png"
        if (pose === "drink") return "assets/whale-drink.png"
        if (pose === "stretch") return "assets/whale-stretch.png"
        if (pose === "run") return "assets/whale-run.png"
        return "assets/whale-hip.png"
    }
    function say(message) {
        phrase = message
        if (collapsed) peekVisible = true
        talking = true
        hideBubble.restart()
    }
    function expandedX() {
        return dockSide < 0 ? 8 : Screen.desktopAvailableWidth - 288
    }
    function remind(kind) {
        if (collapsed) {
            pose = kind
            say(kind === "drink" ? "喝水时间到啦！先喝几口水再继续吧~" : "坐得有点久啦，起来伸伸腰、走一走吧！")
            reminderMotion.restart()
            returnToEdge.restart()
            return
        }
        pose = kind
        say(kind === "drink" ? "喝水时间到啦！先喝几口水再继续吧~" : "坐得有点久啦，起来伸伸腰、走一走吧！")
        reminderMotion.restart()
        returnToEdge.restart()
    }
    function notifyPublish(succeeded) {
        if (collapsed) {
            pose = succeeded ? "run" : "idle"
            say(succeeded ? "打包完成啦！发布产物已经准备好咯~" : "打包没有成功，我们一起看看日志吧。")
            reminderMotion.restart()
            returnToEdge.restart()
            return
        }
        pose = succeeded ? "run" : "idle"
        say(succeeded ? "打包完成啦！发布产物已经准备好咯~" : "打包没有成功，我们一起看看日志吧。")
        reminderMotion.restart()
        returnToEdge.restart()
    }
    function collapseToEdge() {
        if (dockSide === 0) return
        collapsed = true
        talking = false
        peekVisible = false
        x = dockSide < 0 ? 0 : Screen.desktopAvailableWidth - width
    }
    function finishDrag() {
        y = Math.max(0, Math.min(Screen.desktopAvailableHeight - height, y))
        if (x < 42) {
            dockSide = -1
            collapseToEdge()
        } else if (x + width > Screen.desktopAvailableWidth - 42) {
            dockSide = 1
            collapseToEdge()
        } else {
            dockSide = 0
            collapsed = false
            x = Math.max(0, Math.min(Screen.desktopAvailableWidth - width, x))
        }
    }
    function expandFromEdge() {
        if (!collapsed) return
        collapsed = false
        x = expandedX()
        say("我出来啦~ 拖到屏幕边缘可以让我收起来。")
    }
    function randomMoment() {
        if (collapsed || Math.random() > 0.34) return
        pose = Math.random() < 0.78 ? "idle" : "run"
        var words = ["小鲸娘正在看守工作区！", "今天也会顺利发布的！", "尾巴雷达：项目状态良好~"]
        say(words[Math.floor(Math.random() * words.length)])
    }

    Component.onCompleted: {
        x = Screen.desktopAvailableWidth - width - 24
        y = Screen.desktopAvailableHeight - height - 38
    }
    Timer { interval: 900; running: true; repeat: false; onTriggered: petWindow.startupReady = true }
    onCollapsedChanged: {
        if (dockSide > 0) x = Screen.desktopAvailableWidth - width
        y = Math.max(0, Math.min(Screen.desktopAvailableHeight - height, y))
    }
    onWidthChanged: if (collapsed && dockSide > 0) x = Screen.desktopAvailableWidth - width
    onHeightChanged: if (startupReady) y = Math.max(0, Math.min(Screen.desktopAvailableHeight - height, y))

    Timer { id: hideBubble; interval: 4800; onTriggered: { petWindow.talking = false; hidePeek.restart() } }
    Timer { id: hidePeek; interval: 700; onTriggered: if (!petHover.hovered && !petWindow.talking) petWindow.peekVisible = false }
    Timer { interval: 45000; repeat: true; running: petWindow.visible; onTriggered: petWindow.randomMoment() }
    Timer { id: returnToEdge; interval: 9000; onTriggered: { petWindow.pose = "idle"; petWindow.collapseToEdge() } }
    Timer {
        id: drinkReminderTimer; repeat: true
        interval: Math.max(5, manager.drinkInterval) * 60000
        running: manager.petEnabled && manager.drinkReminderEnabled
        onTriggered: petWindow.remind("drink")
    }
    Timer {
        id: standReminderTimer; repeat: true
        interval: Math.max(5, manager.standInterval) * 60000
        running: manager.petEnabled && manager.standReminderEnabled
        onTriggered: petWindow.remind("stretch")
    }
    Connections {
        target: manager
        function onReminderSettingsChanged() {
            if (manager.petEnabled && manager.drinkReminderEnabled) drinkReminderTimer.restart()
            else drinkReminderTimer.stop()
            if (manager.petEnabled && manager.standReminderEnabled) standReminderTimer.restart()
            else standReminderTimer.stop()
        }
        function onStatusChanged() {
            if (!manager.petEnabled) return
            if (manager.status.startsWith("发布成功")) { petWindow.notifyPublish(true); return }
            if (manager.status.startsWith("发布失败")) { petWindow.notifyPublish(false); return }
            if (petWindow.collapsed) return
            if (manager.status.startsWith("已保存")) petWindow.say("保存好啦，我会替你记住的！")
        }
    }

    Rectangle {
        id: bubble
        z: 1
        visible: petWindow.talking
        x: petWindow.collapsed && petWindow.dockSide < 0 ? 8 : petWindow.width - width - 8
        y: 8; width: 210; height: Math.max(44, bubbleText.implicitHeight + 22); radius: 17
        color: petWindow.surface; border.width: 1; border.color: petWindow.line
        opacity: petWindow.talking ? 0.96 : 0
        scale: petWindow.talking ? 1 : 0.88
        transformOrigin: Item.BottomRight
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }
        Rectangle {
            id: bubbleTail
            x: petWindow.collapsed && petWindow.dockSide < 0 ? 37 : parent.width - width - 37
            y: parent.height - height / 2 - 1
            width: 12; height: 12; rotation: 45
            color: petWindow.surface; border.color: petWindow.line
        }
        Rectangle {
            anchors.horizontalCenter: bubbleTail.horizontalCenter
            anchors.bottom: parent.bottom
            width: 17; height: 9
            color: petWindow.surface
        }
        Text {
            id: bubbleText
            anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 11
            anchors.verticalCenter: parent.verticalCenter
            text: petWindow.phrase; textFormat: Text.PlainText
            color: petWindow.ink; font.pixelSize: 12; wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
        }
    }

    Image {
        id: petImage
        property bool largePeek: petWindow.collapsed && (petWindow.peekVisible || petWindow.talking)
        property real naturalAspect: sourceSize.height > 0 ? sourceSize.width / sourceSize.height : 0.75
        x: !petWindow.collapsed ? petWindow.width - width - 10
            : (petWindow.dockSide < 0 ? 0 : petWindow.width - width)
        y: petWindow.talking ? Math.max(petWindow.collapsed ? 4 : 66, bubble.y + bubble.height + 18)
            : petWindow.collapsed ? (largePeek ? 4 : 2) : 66
        // hidden 图是重新绘制的紧凑姿势；95px 对应原始 1337px 画布下的
        // 172px 人物缩放比例，因此与悬浮探头切换时五官大小保持一致。
        height: petWindow.collapsed ? (largePeek ? 172 : 95) : 232
        width: height * naturalAspect
        fillMode: Image.PreserveAspectFit
        mirror: petWindow.collapsed && petWindow.dockSide < 0
        source: petWindow.sourceForPose()
        property real bounce: 0
        transform: Translate { y: petImage.bounce }
        SequentialAnimation on bounce {
            running: petWindow.visible && !petWindow.collapsed; loops: Animation.Infinite
            NumberAnimation { to: -5; duration: petWindow.pose === "run" ? 300 : 950; easing.type: Easing.OutQuad }
            NumberAnimation { to: 1; duration: petWindow.pose === "run" ? 300 : 950; easing.type: Easing.InQuad }
        }
        SequentialAnimation {
            id: reminderMotion
            NumberAnimation { target: petImage; property: "rotation"; to: -4; duration: 180; easing.type: Easing.OutBack }
            NumberAnimation { target: petImage; property: "rotation"; to: 4; duration: 260; easing.type: Easing.InOutQuad }
            NumberAnimation { target: petImage; property: "rotation"; to: 0; duration: 180; easing.type: Easing.OutQuad }
        }
    }

    Popup {
        id: petMenu
        width: 140; height: 50; padding: 5
        x: (petWindow.width - width) / 2
        y: petWindow.height - height - 8
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle {
            radius: 12; color: petWindow.surface; border.width: 1; border.color: petWindow.line
            Rectangle { x: 2; y: 3; width: parent.width - 4; height: parent.height; radius: 12; color: "#000000"; opacity: 0.07; z: -1 }
        }
        contentItem: Button {
            width: 130; height: 40
            contentItem: Item {
                Row {
                    anchors.centerIn: parent; spacing: 7
                    Text { text: "⊘"; color: "#E25567"; font.pixelSize: 15; height: 20; verticalAlignment: Text.AlignVCenter }
                    Text { text: "隐藏宠物"; color: petWindow.ink; font.pixelSize: 12; font.weight: Font.DemiBold; height: 20; verticalAlignment: Text.AlignVCenter }
                }
            }
            background: Rectangle { radius: 9; color: parent.hovered ? (manager.theme === "数码宝贝" ? "#263E52" : "#F3F5FA") : "transparent" }
            onClicked: { petMenu.close(); manager.setPetEnabled(false) }
        }
    }

    HoverHandler {
        id: petHover
        cursorShape: dragHandler.active ? Qt.ClosedHandCursor : Qt.OpenHandCursor
        onHoveredChanged: {
            if (!petWindow.collapsed || petWindow.talking) return
            if (hovered) { hidePeek.stop(); petWindow.peekVisible = true }
            else hidePeek.restart()
        }
    }
    DragHandler {
        id: dragHandler
        target: null
        acceptedButtons: Qt.LeftButton
        dragThreshold: 4
        onActiveChanged: {
            if (active) {
                if (petWindow.collapsed) petWindow.expandFromEdge()
                petWindow.moved = true
                petWindow.startSystemMove()
            } else if (petWindow.moved) {
                petWindow.finishDrag()
                petWindow.moved = false
            }
        }
    }
    TapHandler {
        acceptedButtons: Qt.LeftButton
        gesturePolicy: TapHandler.DragThreshold
        onTapped: {
            if (petWindow.collapsed) petWindow.expandFromEdge()
            petWindow.pose = Math.random() < 0.82 ? "idle" : "run"
            var replies = ["嘿嘿，被发现啦！", "小鲸娘会一直陪着你的~", "摸摸收到！精神满满！", "要一起打开新项目吗？"]
            petWindow.say(replies[Math.floor(Math.random() * replies.length)])
        }
        onDoubleTapped: manager.showMainWindow()
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: { if (petWindow.collapsed) petWindow.peekVisible = true; petMenu.open() }
    }
}
