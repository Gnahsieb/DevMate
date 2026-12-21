import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

ListView {
    id: tree
    objectName: "studioProjects"
    required property var groups
    required property string symbols
    required property int projectIndex
    required property string activeId
    required property bool busy
    required property bool modelActive
    signal selectProject(int index)
    signal newThread(int index)
    signal openThread(string key)
    signal menuRequested(string key, real sceneX, real sceneY)
    property var folded: ({})
    property var expanded: ({})
    readonly property color secondary: ManagerPalette.softInk
    readonly property color primary: ManagerPalette.ink
    readonly property color highlight: ManagerPalette.digital ? "#83cbff" : "#3165ce"
    readonly property color activeFill: ManagerPalette.digital ? "#183c56" : "#e7eaf0"
    readonly property int limit: 5
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    spacing: 1
    ScrollBar.vertical: ScrollBar { width: 5 }
    function groupKey(group) { return "group:" + typeof group.id + "/" + String(group.id) }
    function flatten() {
        let entries = []
        for (const group of groups) {
            const key = groupKey(group)
            const open = !folded[key]
            const count = group.rows.length
            entries.push({kind:"folder", key:key, name:group.name, idx:group.index,
                          archived:group.archived, draft:group.draft, open:open, count:count})
            if (!open || !count) continue
            let shown = 0
            const start = entries.length
            for (let i=0; i<count; ++i) {
                const row = group.rows[i]
                if (!row.pending && !row.pinned && shown++ >= limit && !expanded[key] && row.id !== activeId) continue
                entries.push({kind:"thread", key:key, item:row})
            }
            const omitted = count - (entries.length-start)
            if (omitted || (expanded[key] && shown > limit))
                entries.push({kind:"more", key:key, rest:omitted})
        }
        return entries
    }
    function toggle(key) {
        let next = Object.assign({}, folded)
        next[key] = !next[key]
        folded = next
    }
    // Rebuilding the flattened list destroys the clicked delegate synchronously.
    function activateProject(info, create) {
        const idx = info.idx
        if (create || (idx >= 0 && idx !== projectIndex)) {
            if (!info.open) toggle(info.key)
            if (create) newThread(idx)
            else selectProject(idx)
        } else if (info.count) toggle(info.key)
        else if (idx >= 0) selectProject(idx)
    }
    function reveal(key) {
        if (!key) return
        for (const group of groups) {
            if (group.rows.some(function(r) {return r.id === key})) {
                const k = groupKey(group)
                if (folded[k]) toggle(k)
                Qt.callLater(function() {
                    const pos = tree.model.findIndex(function(entry) {
                        return entry.kind === "thread" && entry.item.id === key
                    })
                    if (pos >= 0) tree.positionViewAtIndex(pos, ListView.Contain)
                })
                break
            }
        }
    }
    function stamp(created) {
        if (!created || created.length < 16) return ""
        let today = Qt.formatDateTime(new Date(), "yyyy-MM-dd")
        return created.slice(0,10) === today ? created.slice(11,16) : created.slice(5,10).replace("-", "/")
    }
    onActiveIdChanged: if (activeId) Qt.callLater(function(){tree.reveal(tree.activeId)})
    model: flatten()

    component Glyph: Text {
        font.family: tree.symbols; font.pixelSize: 14
        color: tree.secondary
        horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter
    }
    component Label: Text {
        font.pixelSize: 13; textFormat: Text.PlainText
        color: tree.primary; elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component SmallButton: AbstractButton {
        id: small
        property string glyph
        property string hint
        width: 26; height: 26
        hoverEnabled: true; Accessible.name: hint
        ToolTip.text: hint; ToolTip.visible: hovered && !!hint; ToolTip.delay: 550
        background: Rectangle {
            radius: 6
            color: small.hovered || small.visualFocus ? ManagerPalette.surface : "transparent"
        }
        contentItem: Glyph { text: small.glyph; font.pixelSize: 12; color: tree.primary }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    delegate: Loader {
        id: entry
        required property var modelData
        required property int index
        readonly property var info: modelData
        width: tree.width
        height: info.kind === "folder" ? (index === 0 ? 36 : 42) : (info.kind === "more" ? 28 : 33)
        sourceComponent: info.kind === "folder" ? folder : info.kind === "more" ? more : thread
        Component {
            id: folder
            Item {
                readonly property var dataRow: entry.info
                readonly property bool current: dataRow.idx >= 0 && dataRow.idx === tree.projectIndex
                Rectangle {
                    id: folderBar
                    anchors.bottom: parent.bottom; width: parent.width; height: 35
                    radius: 8; color: folderHover.hovered ? ManagerPalette.hoverFill : "transparent"
                    HoverHandler { id: folderHover; cursorShape: Qt.PointingHandCursor }
                    AbstractButton {
                        id: open
                        objectName: "sidebarProject" + entry.info.idx
                        anchors.fill: parent
                        anchors.leftMargin: entry.info.count ? 22 : 0
                        anchors.rightMargin: add.visible ? 28 : 0
                        hoverEnabled: true
                        Accessible.name: entry.info.name
                        ToolTip.text: entry.info.name
                        ToolTip.visible: hovered && projectLabel.truncated; ToolTip.delay: 500
                        contentItem: RowLayout {
                            spacing: 8
                            Item { visible: !entry.info.count; Layout.preferredWidth: 14 }
                            Glyph {
                                text: entry.info.archived ? "\uE8B9" : "\uE8B7"
                                color: folderBar.parent.current ? tree.highlight : tree.secondary
                                font.pixelSize: 15
                            }
                            Label {
                                id: projectLabel
                                Layout.fillWidth: true; Layout.minimumWidth: 0
                                text: entry.info.name + (entry.info.archived ? " · 历史" : entry.info.draft ? " · 草稿" : "")
                                font.weight: folderBar.parent.current ? Font.DemiBold : Font.Medium
                                color: folderBar.parent.current ? tree.primary : tree.secondary
                            }
                        }
                        onClicked: tree.activateProject(entry.info, false)
                    }
                    SmallButton {
                        objectName: "foldProject" + entry.info.idx
                        visible: !!entry.info.count
                        width: 21; anchors.verticalCenter: parent.verticalCenter
                        glyph: entry.info.open ? "\uE70D" : "\uE76C"
                        hint: entry.info.open ? "折叠对话" : "展开对话"
                        contentItem: Glyph { text: parent.glyph; font.pixelSize: 10 }
                        onClicked: tree.toggle(entry.info.key)
                    }
                    SmallButton {
                        id: add; objectName: "newUnderProject" + entry.info.idx
                        visible: entry.info.idx >= 0 && (folderHover.hovered || folderBar.parent.current || visualFocus)
                        enabled: !tree.busy
                        anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                        glyph: "\uE70F"; hint: tree.modelActive ? "在该项目下新建对话" : "在该项目下新建任务"
                        onClicked: tree.activateProject(entry.info, true)
                    }
                }
            }
        }
        Component {
            id: thread
            Rectangle {
                id: threadRow
                readonly property var record: entry.info.item
                readonly property bool selected: record.id === tree.activeId
                radius: 8
                color: selected ? tree.activeFill : rowHot.hovered || launch.visualFocus ? ManagerPalette.hoverFill : "transparent"
                HoverHandler { id: rowHot; cursorShape: Qt.PointingHandCursor }
                function menuAt(point) {
                    if (!record.pending) tree.menuRequested(record.id,point.x,point.y)
                }
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: function(eventPoint) { threadRow.menuAt(eventPoint.scenePosition) }
                }
                AbstractButton {
                    id: launch
                    objectName: "recentTask" + threadRow.record.recent
                    anchors.fill: parent; anchors.rightMargin: actions.visible ? 31 : 0
                    hoverEnabled: true; Accessible.name: threadRow.record.title
                    ToolTip.visible: hovered && threadTitle.truncated
                    ToolTip.text: threadRow.record.title; ToolTip.delay: 560
                    onClicked: tree.openThread(threadRow.record.id)
                    Keys.onMenuPressed: threadRow.menuAt(mapToItem(null,width-14, height))
                    contentItem: RowLayout {
                        spacing: 6
                        Item { Layout.preferredWidth: 34 }
                        Glyph {
                            visible: !!threadRow.record.pinned
                            objectName: "pinnedMark" + threadRow.record.recent
                            text: "\uE718"; color: tree.highlight; font.pixelSize: 12
                        }
                        Label {
                            id: threadTitle
                            objectName: "threadTitle" + threadRow.record.recent
                            Layout.fillWidth: true; Layout.minimumWidth: 0
                            text: (!threadRow.record.chat && tree.modelActive ? "本地 · " : "") + threadRow.record.title
                            color: threadRow.selected ? tree.primary : (ManagerPalette.digital ? "#d3e3ef" : "#383e49")
                        }
                        Rectangle {
                            visible: !!threadRow.record.pending
                            implicitWidth: 7; implicitHeight: 7; radius: 4
                            color: tree.highlight; Layout.rightMargin: 12
                        }
                        Label {
                            visible: !actions.visible && !threadRow.record.pending
                            text: tree.stamp(threadRow.record.created)
                            font.pixelSize: 11; color: tree.secondary; Layout.rightMargin: 8
                        }
                    }
                }
                SmallButton {
                    id: actions
                    objectName: "threadMore" + threadRow.record.recent
                    anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                    visible: !threadRow.record.pending && (threadRow.selected || rowHot.hovered || launch.visualFocus || visualFocus)
                    glyph: "\uE712"; hint: "更多操作"
                    onClicked: threadRow.menuAt(mapToItem(null,0,height))
                }
            }
        }
        Component {
            id: more
            AbstractButton {
                id: revealMore; objectName: "moreThreads" + entry.info.key
                hoverEnabled: true
                contentItem: Label {
                    leftPadding: 40; font.pixelSize: 12; color: tree.secondary
                    text: entry.info.rest ? "显示其余 " + entry.info.rest + " 条" : "收起更多"
                }
                background: Rectangle { radius: 7; color: revealMore.hovered ? ManagerPalette.hoverFill : "transparent" }
                onClicked: {
                    let next = Object.assign({}, tree.expanded)
                    next[entry.info.key] = !next[entry.info.key]
                    tree.expanded = next
                }
            }
        }
    }
}
