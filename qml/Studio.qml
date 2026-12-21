import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "controls"

Item {
    id: studio
    objectName: "studio"
    signal projectsRequested()
    signal deleteProjectRequested()
    signal settingsRequested()
    signal modelsRequested()
    signal svnRequested()
    signal addRequested()
    signal runLogRequested(int index)
    signal publishLogRequested(int index)

    readonly property var tasks: manager.workbench
    readonly property var agent: tasks.agent
    readonly property var models: tasks.models
    readonly property bool generating: tasks.busy && (!!models.active || agent.active)
    readonly property var profile: manager.current
    readonly property bool hasProject: !!profile.root
    readonly property color ink: ManagerPalette.ink
    readonly property color sub: ManagerPalette.muted
    readonly property color accent: ManagerPalette.accent
    readonly property color paper: ManagerPalette.surface
    readonly property color fog: ManagerPalette.surface2
    readonly property color stroke: ManagerPalette.line
    property string page: "home"
    property var request: ({})
    property string attachment: ""
    property string folder: ""
    readonly property bool chatPage: page === "chat"
    readonly property bool managing: page === "projects"
    readonly property alias projectContainer: projectHost
    readonly property bool editorPage: homePage || chatPage
    property string turnId: ""
    property var exchanges: []
    property var pending: ({})
    property string queuedText: ""
    property bool stopPending: false
    function stopRunning() { stopPending = true; tasks.cancel() }
    function queueNext() {
        if (!composer.allowFollowUp || !composer.text.trim()) return
        queuedText = composer.text.trim()
        composer.text = ""
    }
    function nextMessage() {
        if ((!request.code && request.route !== "auto") || !pending.ai) return ""
        if (queuedText) return queuedText
        if (pending.key === draftKey) return composer.text
        return drafts[pending.key] ? drafts[pending.key].text : ""
    }
    property string failure: ""
    property string draftKey: ""
    property var drafts: ({})
    property string observedProject: ""
    readonly property bool sendingHere: generating && pending.key === draftKey
    readonly property bool pendingNew: generating && !!pending.key && pending.key.startsWith("new/")
    readonly property string pendingId: "@pending"
    readonly property bool projectMatches: !exchanges.length || exchanges[0].projectId === profile.id ||
                                            (!exchanges[0].project && !hasProject)
    readonly property var activeRecord: tasks.history.find(function(row) {return row.id === studio.turnId}) || ({})
    readonly property string chatTitle: activeRecord.title || (exchanges.length ? exchanges[0].title : pending.title || "新对话")
    property var menuRecord: ({})
    property var menuMessage: ({})
    readonly property bool serviceChanged: !!(turnId && models.active && models.endpoint && tasks.changedService(turnId))
    property var task: ({})
    property string activeFilter: ""
    property var templateTask: ({})
    readonly property var skills: tasks.skills
    function titleFor(key) {
        let entry = skills.find(function(row) { return row.name === key })
        return entry ? entry.title : "任务规划"
    }
    function openPage(dest) {
        if (dest === "skills") tasks.refreshSkills()
        activeFilter = ""
        search.clear()
        page = dest
        viewTop()
    }
    function viewTop() { mainScroll.contentY = 0 }
    function inputState() {
        return {text:composer.text, file:attachment, folder:folder}
    }
    function restoreInput(state) {
        composer.text = state ? state.text : ""
        attachment = state ? state.file : ""
        folder = state ? state.folder || "" : ""
    }
    function activateEditor(id) {
        let key = id ? "turn/" + id : "new/" + String(profile.id)
        if (key !== draftKey) {
            if (draftKey && hasDraft) drafts[draftKey] = inputState()
            draftKey = key
            restoreInput(drafts[key])
            delete drafts[key]
            failure = ""
        }
        turnId = id
        exchanges = id ? tasks.conversation(id) : []
    }
    function startNew() {
        let fromThread = !!turnId
        activateEditor("")
        if (!fromThread || templateTask.id) restoreInput(null)
        failure = ""
        openPage("home")
        composer.focusEditor()
    }
    function useTemplate(row) {
        if (tasks.busy) return
        templateTask = row
        if ((hasDraft && !turnId) || (row.id && turnId && drafts["new/" + String(profile.id)])) replaceDraft.open()
        else applyTemplate()
    }
    function applyTemplate() {
        startNew()
        if (!templateTask.id) return
        if (templateTask.file) {
            composer.text = "/brief " + (templateTask.steps.length ?
                templateTask.steps.map(function(step){ return "- " + step }).join("\n") : templateTask.answer || templateTask.prompt)
        } else {
            const name = templateTask.skill || (templateTask.mode !== "plan" ? templateTask.mode : "")
            composer.text = (name ? "/" + name + " " : "") + (name === "test" ? "" : templateTask.prompt)
        }
        composer.focusEditor()
    }
    function insertSkill(name) {
        if (tasks.busy) return
        if (turnId && !projectMatches) activateEditor("")
        openPage(turnId ? "chat" : "home")
        composer.insertCommand(name)
    }
    function attach() {
        let paths = tasks.pickFiles()
        if (paths) {
            const list = attachment ? attachment.split("\n") : []
            for (const file of paths.split("\n")) if (!list.includes(file)) list.push(file)
            if (list.length > 8) manager.feedback("info", "一次最多添加 8 个文件")
            else attachment = list.join("\n")
        }
        composer.focusEditor()
    }
    function configureExecution(consumeCommand) {
        if (tasks.busy) return
        if (!hasProject) { manager.feedback("info", "请先在下方选择项目"); return }
        if (consumeCommand) composer.text = ""
        agentDialog.configure()
    }
    function send() {
        if (tasks.busy || !composer.canSubmit) return
        if (turnId && !projectMatches) { manager.feedback("error","请切换到原项目继续对话"); return }
        let cmd = tasks.command(composer.text, turnId, !!attachment)
        if (cmd.error) { manager.feedback("error", cmd.error); composer.focusEditor(); return }
        if (cmd.route === "help") { composer.text = ""; openPage("skills"); return }
        if (cmd.route === "scope") { configureExecution(true); return }
        if (cmd.route === "brief" && !cmd.prompt && !attachment) { attach(); return }
        const code = ["write","review","read","test"].includes(cmd.route)
        if ((turnId || code || cmd.route === "auto") && !models.active && !cmd.local) {
            manager.feedback("info", "请先选择模型。离线可用 /plan、/replace 或 /test。")
            composer.focusEditor()
            return
        }
        if (!hasProject && (code || ["inspect","guide"].includes(cmd.route))) {
            manager.feedback("info", "请在下方选择要操作的项目")
            return
        }
        if (folder && !code && cmd.route !== "auto") {
            manager.feedback("info", "该技能不访问项目文件，请先移除上方文件夹")
            return
        }
        request = {route:cmd.route, skill:cmd.skill, prompt:cmd.prompt, code:code, key:draftKey,
                   text:composer.text, attachment:attachment, folder:folder, projectId:profile.id, rootPath:profile.root,
                   access:agent.access, model:models.model, endpoint:models.endpoint}
        submitRequest()
    }
    function submitRequest() {
        if (tasks.busy || request.key !== draftKey || request.projectId !== profile.id ||
            request.model !== models.model || request.endpoint !== models.endpoint || request.access !== agent.access ||
            request.text !== composer.text || request.attachment !== attachment || request.folder !== folder) {
            manager.feedback("error", "输入、项目、权限或模型已变化，请重新发送")
            return
        }
        let input = inputState()
        let file = composer.fileName
        let ai = !!models.active || request.code
        let prompt = request.prompt
        const skill = request.skill
        let type = ["chat", "auto"].includes(request.route) || request.code ? "plan" : request.route
        let title = prompt.trim().split("\n")[0].slice(0,75) || file || titleFor(skill || type)
        stopPending = false
        pending = {key:draftKey, input:input, ai:ai, prompt:input.text.trim(),
                   file:[folder, file].filter(Boolean).join("、"), projectId:profile.id, project:hasProject ? profile.name : "", title:title}
        failure = ""
        if (ai) {
            restoreInput(null)
            openPage("chat")
            transcript.latest()
        }
        if (request.code) {
            agent.runTask(prompt, input.file, turnId, request.route, skill, input.folder)
        } else {
            tasks.submit(type, prompt, input.file, turnId, true, true,
                         request.route === "auto" ? "auto" : skill, input.folder)
        }
    }
    function openTask(id) {
        if (id === pendingId) {
            if (!pendingNew) return
            const idx = manager.profileIndex(pending.projectId)
            if (idx >= 0 && idx !== manager.currentIndex) manager.select(idx)
            if (profile.id !== pending.projectId) return
            activateEditor("")
            openPage("chat")
            transcript.latest()
            return
        }
        let row = tasks.item(id)
        if (!row.id) return
        if (profile.id !== row.projectId && row.project) {
            let index = manager.profileIndex(row.projectId)
            if (index >= 0) manager.select(index)
        }
        if (row.answer) {
            activateEditor(id)
            openPage("chat")
            transcript.openConversation()
            Qt.callLater(composer.focusEditor)
            return
        }
        task = row
        page = "detail"
        viewTop()
    }
    function onProjectSwitch() {
        if (activeFilter) activeFilter = profile.root ? profile.id : ""
        if (String(profile.id) === observedProject) return
        observedProject = String(profile.id)
        activateEditor("")
        if (chatPage) openPage("home")
    }
    Connections {
        target: studio.agent
        function onRestored(key) {
            if (studio.turnId) studio.exchanges = studio.tasks.conversation(studio.turnId)
        }
    }
    AgentSetup {
        id: agentDialog
        agent: studio.agent; models: studio.models; projectName: studio.projectName
        onConfigured: manager.feedback("info", "执行设置已更新")
        onClosed: if (studio.editorPage && !studio.tasks.busy) Qt.callLater(composer.focusEditor)
    }
    AgentReport { tasks: studio.tasks; symbols: studio.symbols }
    Connections {
        target: studio.tasks
        function onWorkspaceRequested(route) {
            // The backend keeps the current turn, attachment snapshot and elapsed clock.
            studio.request = Object.assign({}, studio.request, {code:true, route:route})
        }
        function onSubmitted(id) {
            let next = studio.nextMessage()
            let queued = !!studio.queuedText && !studio.stopPending
            studio.queuedText = ""
            const previous = studio.pending.key
            let here = previous === studio.draftKey
            let visibleEditor = studio.editorPage
            if (here) {
                studio.restoreInput(null)
                studio.failure = ""
                if (studio.pending.ai) {
                    studio.activateEditor(id)
                    if (visibleEditor) {
                        studio.openPage("chat")
                        Qt.callLater(composer.focusEditor)
                    }
                } else if (visibleEditor) studio.openTask(id)
            }
            if (next) {
                if (!here) {
                    delete studio.drafts[previous]
                    studio.drafts["turn/" + id] = {text:next, file:"", folder:""}
                } else {
                    composer.text = next
                    const original = studio.request
                    if (visibleEditor && queued) Qt.callLater(function() {
                        if (studio.turnId === id && studio.chatPage && !studio.tasks.busy &&
                            studio.profile.id === original.projectId && studio.profile.root === original.rootPath &&
                            studio.agent.access === original.access && studio.models.model === original.model &&
                            studio.models.endpoint === original.endpoint && composer.text === next &&
                            !studio.folder && !studio.attachment) studio.send()
                    })
                }
            }
            if (!here || !visibleEditor) manager.feedback("success", "已保存，可在左侧项目下查看")
            studio.pending = ({})
        }
        function onFailed(message) {
            let next = studio.nextMessage()
            studio.queuedText = ""
            if (next && studio.pending.input) {
                studio.pending.input.text += "\n\n" + next
            }
            if (studio.pending.key === studio.draftKey) {
                studio.restoreInput(studio.pending.input)
                if (studio.pending.ai && studio.chatPage) {
                    studio.failure = message
                    if (!message && !studio.turnId) studio.openPage("home")
                    Qt.callLater(composer.focusEditor)
                }
            } else if (studio.pending.key) studio.drafts[studio.pending.key] = studio.pending.input
            studio.pending = ({})
        }
    }

    component Txt: Text {
        color: studio.ink
        font.pixelSize: 14
        textFormat: Text.PlainText
        elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter
    }
    component Body: Txt {
        font.pixelSize: 13
        wrapMode: Text.Wrap
        elide: Text.ElideNone
        lineHeight: 1.22
        color: studio.sub
    }
    component Box: Rectangle {
        radius: 15
        color: studio.paper
        border.color: studio.stroke
        border.width: 1
    }

    component SectionTitle: Txt {
        font.pixelSize: 18
        font.weight: Font.DemiBold
    }
    component MenuPanel: Popup {
        width: 210; padding: 5; margins: 12
        background: Box { radius: 11 }
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        onOpened: forceActiveFocus()
    }
    component MenuRow: SidebarEntry {
        id: option
        width: parent ? parent.width : 0
        implicitHeight: 37
        opacity: enabled ? 1 : 0.5
        leftPadding: 12
        contentItem: RowLayout {
            Txt { text: option.text; Layout.fillWidth: true; Layout.minimumWidth: 0; font.pixelSize: 13 }
            Glyph { visible: option.selected; text: "\uE73E"; font.pixelSize: 13 }
        }
        background: Rectangle {
            radius: 7
            color: option.hovered || option.visualFocus ? studio.hoverFill : "transparent"
        }
    }
    component Empty: Column {
        property string title
        property string helper
        spacing: 10
        Txt { text: parent.title; font.pixelSize: 16; font.weight: Font.DemiBold; anchors.horizontalCenter: parent.horizontalCenter }
        Body { text: parent.helper; horizontalAlignment: Text.AlignHCenter; anchors.horizontalCenter: parent.horizontalCenter; width: parent.width }
    }

    function stateKey(index) { return profile.id + "::" + index }
    function packageComponent(index) {
        if ((manager.publishStates[stateKey(index)] || {}).running) publishLogRequested(index)
        else manager.publish(index)
    }

    readonly property bool homePage: page === "home"
    readonly property bool low: height < 720
    readonly property bool dark: ManagerPalette.digital
    readonly property color rail: ManagerPalette.rail
    readonly property color hoverFill: ManagerPalette.hoverFill
    readonly property color softInk: ManagerPalette.softInk
    readonly property color rule: ManagerPalette.rule
    readonly property string symbols: Qt.fontFamilies().indexOf("Segoe Fluent Icons") !== -1 ? "Segoe Fluent Icons" : "Segoe MDL2 Assets"
    readonly property string projectName: hasProject ? profile.name : "选择项目"
    readonly property bool hasDraft: !!(composer.text.trim() || attachment || folder)
    property bool sidebarVisible: true
    onProfileChanged: if (observedProject) onProjectSwitch()
    Component.onCompleted: {
        studio.onProjectSwitch()
        Qt.callLater(function() {
            if (studio.visible && studio.homePage) composer.focusEditor()
        })
    }

    function searchTasks() {
        openPage("history")
        search.forceActiveFocus()
    }
    function showEditor() {
        if (chatPage && !sendingHere) activateEditor("")
        openPage(turnId || sendingHere ? "chat" : "home")
        composer.focusEditor()
    }
    function selectProject(index) {
        manager.select(index)
        if (!managing) showEditor()
    }
    function showProjects() {
        componentPopup.close()
        projectsRequested()
    }
    Shortcut { sequence: "Ctrl+N"; enabled: studio.visible && !tasks.busy; onActivated: studio.useTemplate({}) }
    Shortcut { sequence: "Ctrl+K"; enabled: studio.visible; onActivated: studio.searchTasks() }
    Shortcut { sequence: "Ctrl+B"; enabled: studio.visible; onActivated: studio.sidebarVisible = !studio.sidebarVisible }

    component Glyph: Txt {
        font.family: studio.symbols
        font.pixelSize: 16
        horizontalAlignment: Text.AlignHCenter
        color: studio.ink
    }
    component FlatAction: AbstractButton {
        id: flat
        property string glyph: ""
        property string trailing: ""
        property string hint: ""
        property string keyHint: ""
        property bool active: false
        property bool quiet: false
        property int glyphSize: 16
        property int pixels: 14
        property int inset: 10
        property int gap: 10
        property int weight: Font.Normal
        property color foreground: quiet ? studio.softInk : studio.ink
        property color selectedFill: studio.hoverFill
        implicitHeight: 36
        implicitWidth: Math.max(32, label.implicitWidth + (glyph ? glyphSize + (text ? gap : 0) : 0)
                                      + (trailing ? 12 + gap : 0) + inset*2)
        focusPolicy: Qt.StrongFocus
        hoverEnabled: true
        opacity: enabled ? 1 : 0.45
        Accessible.name: text || hint
        ToolTip.text: hint
        ToolTip.visible: hovered && !!hint
        ToolTip.delay: 550
        background: Rectangle {
            radius: 8
            color: flat.down || flat.active ? flat.selectedFill : flat.hovered ? studio.hoverFill : "transparent"
            border.width: flat.visualFocus ? 1 : 0
            border.color: studio.accent
        }
        contentItem: Item {
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: flat.text ? flat.inset : 0
                anchors.rightMargin: flat.text ? flat.inset : 0
                spacing: flat.gap
                Glyph {
                    visible: !!flat.glyph
                    text: flat.glyph
                    font.pixelSize: flat.glyphSize
                    color: flat.foreground
                    Layout.preferredWidth: flat.glyphSize
                    Layout.fillWidth: !flat.text
                }
                Txt {
                    id: label
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    visible: !!flat.text
                    text: flat.text; font.pixelSize: flat.pixels; font.weight: flat.weight
                    color: flat.foreground
                }
                Txt {
                    visible: !!flat.keyHint && flat.hovered && studio.width >= 1100
                    text: flat.keyHint; color: studio.softInk; font.pixelSize: 11
                }
                Glyph {
                    visible: !!flat.trailing; text: flat.trailing; color: studio.softInk
                    font.pixelSize: 11; Layout.preferredWidth: 12
                }
            }
        }
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    Rectangle { anchors.fill: parent; color: paper }
    Rectangle {
        id: sidebar
        objectName: "studioSidebar"
        color: rail
        width: sidebarVisible ? (studio.width < 1160 ? 236 : 264) : 0
        visible: sidebarVisible; height: parent.height; clip: true
        Rectangle { width: 1; height: parent.height; anchors.right: parent.right; color: rule }
        ColumnLayout {
            anchors.fill: parent; anchors.leftMargin: 11; anchors.rightMargin: 12
            anchors.topMargin: 13; anchors.bottomMargin: 12
            spacing: 2
            RowLayout {
                Layout.fillWidth: true; Layout.bottomMargin: 15
                FlatAction {
                    objectName: "nav_home"
                    text: "DevMate"; weight: Font.DemiBold; pixels: 16
                    implicitWidth: 136; implicitHeight: 36
                    contentItem: Row {
                        leftPadding: 8; spacing: 9
                        Image {
                            objectName: "managerLogo"
                            source: "../project-manager-icon.png"; width: 28; height: 28
                            fillMode: Image.PreserveAspectFit; anchors.verticalCenter: parent.verticalCenter
                            sourceSize.width: 84; mipmap: true
                        }
                        Txt {
                            text: "DevMate"; font.pixelSize: 17; font.weight: Font.DemiBold
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }
                    hint: studio.homePage ? "" : "回到工作台"
                    onClicked: studio.showEditor()
                }
                Item { Layout.fillWidth: true }
                FlatAction {
                    objectName: "hideSidebar"; glyph: "\uE8A0"; quiet: true
                    hint: "收起侧栏  Ctrl+B"; implicitWidth: 32; implicitHeight: 32
                    onClicked: studio.sidebarVisible = false
                }
            }
            FlatAction {
                objectName: "newTask"; text: models.active ? "新建对话" : "新建任务"; glyph: "\uE70F"; keyHint: "Ctrl+N"
                active: homePage; Layout.fillWidth: true
                enabled: !tasks.busy; onClicked: studio.useTemplate({})
            }
            FlatAction {
                objectName: "allTasks"; text: models.active ? "搜索对话" : "搜索任务"; glyph: "\uE721"; keyHint: "Ctrl+K"
                active: page === "history"; Layout.fillWidth: true; onClicked: studio.searchTasks()
            }
            FlatAction {
                objectName: "nav_projects"; text: "项目管理"; glyph: "\uE8B7"
                active: managing; Layout.fillWidth: true; onClicked: studio.showProjects()
            }
            FlatAction {
                objectName: "nav_library"; text: "软件资料库"; glyph: "\uE8A5"
                active: page === "library"; Layout.fillWidth: true; onClicked: studio.openPage("library")
            }
            FlatAction {
                objectName: "nav_skills"; text: "技能中心"; glyph: "\uECA5"
                active: page === "skills"; Layout.fillWidth: true; onClicked: studio.openPage("skills")
            }
            RowLayout {
                Layout.fillWidth: true; Layout.topMargin: 18; Layout.leftMargin: 10
                Txt { text: "项目"; font.pixelSize: 12; color: softInk; Layout.fillWidth: true }
                FlatAction {
                    objectName: "importProject"
                    glyph: "\uE710"; hint: "导入项目目录"; quiet: true
                    implicitWidth: 30; implicitHeight: 30; glyphSize: 15
                    onClicked: studio.addRequested()
                }
            }
            FlatAction {
                visible: !manager.sidebarProfiles.some(function(p){return p.linked})
                glyph: "\uE710"; text: "添加项目"; quiet: true; Layout.fillWidth: true
                onClicked: studio.addRequested()
            }
            ProjectThreads {
                id: tree
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                groups: {
                    const list = tasks.projectGroups
                    if (!studio.pendingNew) return list
                    // Show a first turn while it is in flight. Only a complete reply enters the history file.
                    const projectId = pending.project ? pending.projectId : ""
                    const group = list.find(function(g) {return g.id === projectId})
                    const draft = {id:studio.pendingId, title:pending.title, chat:true, pending:true, recent:"Pending"}
                    if (!group) {
                        return list.concat([{id:projectId, name:pending.project || "未关联项目",
                                             index:-1, archived:false, draft:false, rows:[draft]}])
                    }
                    const entries = group.rows.slice()
                    let pos = 0
                    while (pos < entries.length && entries[pos].pinned) ++pos
                    entries.splice(pos,0,draft)
                    return list.map(function(g) {
                        return g.id === projectId ? Object.assign({},g,{rows:entries}) : g
                    })
                }
                symbols: studio.symbols; busy: studio.tasks.busy; modelActive: !!studio.models.active
                projectIndex: manager.currentIndex
                activeId: studio.chatPage ? (studio.sendingHere && studio.pendingNew ? studio.pendingId : studio.turnId)
                                          : studio.page === "detail" ? studio.task.id || "" : ""
                onSelectProject: function(index) { studio.selectProject(index) }
                onNewThread: function(index) {
                    if (manager.currentIndex !== index) manager.select(index)
                    studio.useTemplate({})
                }
                onOpenThread: function(key) { studio.openTask(key) }
                onMenuRequested: function(key, x, y) { studio.threadMenu(key, x, y, {}) }
            }
            FlatAction {
                objectName: "studioSettings"
                text: "设置"; glyph: "\uE713"; Layout.fillWidth: true
                onClicked: studio.settingsRequested()
            }
        }
    }

    Item {
        id: workspace
        anchors.left: sidebar.right; anchors.right: parent.right; height: parent.height

        RowLayout {
            id: topBar
            anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 17
            y: 13; height: 34; spacing: 4
            FlatAction {
                objectName: "showSidebar"
                visible: !sidebarVisible; glyph: "\uE89F"; hint: "展开侧栏  Ctrl+B"
                quiet: true; implicitWidth: 32
                onClicked: studio.sidebarVisible = true
            }
            FlatAction {
                visible: !sidebarVisible; glyph: "\uE70F"; hint: models.active ? "新建对话  Ctrl+N" : "新建任务  Ctrl+N"
                quiet: true; implicitWidth: 32
                enabled: !tasks.busy; onClicked: studio.useTemplate({})
            }
            FlatAction {
                objectName: studio.managing ? "backToStudio" : "returnHome"
                visible: !homePage; glyph: "\uE72B"; hint: "回到工作台"
                implicitWidth: 32; quiet: true
                onClicked: studio.showEditor()
            }
            Txt {
                visible: !homePage
                objectName: "pageTitle"
                text: chatPage ? studio.chatTitle : ({projects:"项目管理", library:"软件资料库", skills:"技能中心",
                    history:models.active ? "搜索对话" : "搜索任务", detail:"任务详情"})[studio.page] || ""
                Layout.minimumWidth: 0
                Layout.maximumWidth: Math.max(120, workspace.width * 0.43)
                font.pixelSize: 16; font.weight: Font.DemiBold
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    enabled: studio.chatPage && !!studio.turnId
                    onTapped: function(eventPoint) {
                        studio.threadMenu(studio.turnId, eventPoint.scenePosition.x, eventPoint.scenePosition.y, {})
                    }
                }
            }
            Glyph {
                visible: studio.chatPage && !!studio.activeRecord.pinned
                text: "\uE718"; color: studio.dark ? "#83cbff" : "#3165ce"; font.pixelSize: 14
            }
            FlatAction {
                id: moreChat; objectName: "chatOptions"
                visible: chatPage && !!turnId
                implicitWidth: 32; glyph: "\uE712"; quiet: true; hint: "对话操作"
                onClicked: {
                    const pt = moreChat.mapToItem(null, 0, moreChat.height+4)
                    studio.threadMenu(studio.turnId,pt.x,pt.y,{})
                }
            }
            Item { Layout.fillWidth: true }
            FlatAction {
                objectName: "stopBackgroundReply"
                visible: generating && (!sendingHere || !chatPage)
                glyph: "\uE71A"; glyphSize: 12; text: "停止生成  " + tasks.elapsedSeconds + " 秒"; pixels: 13
                hint: tasks.progressText + "  ·  " + (pending.title || "停止正在生成的回复")
                onClicked: studio.stopRunning()
            }
            FlatAction {
                id: pageProject; visible: !editorPage && !studio.managing
                Layout.minimumWidth: 0
                text: projectName; trailing: "\uE70D"; quiet: true
                Layout.maximumWidth: 236; pixels: 13; gap: 7
                onClicked: projectMenu.open()
            }
            FlatAction {
                objectName: "projectAdd"; visible: studio.managing
                glyph: "\uE710"; glyphSize: 14; text: "新建方案"; pixels: 13
                onClicked: studio.addRequested()
            }
            FlatAction {
                id: projectOps; objectName: "projectActions"
                glyph: "\uE768"; glyphSize: 13; gap: 7
                text: "项目操作"; pixels: 13; trailing: "\uE70D"
                hint: "运行、打包和组件设置"; active: opsMenu.opened
                onClicked: opsMenu.open()
                MenuPanel {
                    id: opsMenu; width: 220; x: projectOps.width-width; y: projectOps.height+5
                    contentItem: Column {
                        spacing: 1
                        Txt {
                            text: hasProject ? profile.name : "还未选择项目"
                            color: softInk; font.pixelSize: 12
                            width: parent.width; leftPadding: 11; rightPadding: 11; height: 32
                        }
                        MenuRow {
                            objectName: "quickRun"; text: "一键运行"
                            enabled: hasProject && !manager.launchBusy && !!profile.components.length
                            onClicked: { opsMenu.close(); executeDialog.open() }
                        }
                        MenuRow {
                            objectName: "quickPackage"; text: "打包发布"
                            enabled: hasProject && packageMenu.available.length > 0
                            onClicked: { opsMenu.close(); packageMenu.open() }
                        }
                        MenuRow {
                            objectName: "toggleWorkspace"; text: "项目组件"
                            onClicked: { opsMenu.close(); componentPopup.open() }
                        }
                        MenuRow {
                            text: "打开打包文件夹"
                            onClicked: { opsMenu.close(); manager.openPublishRoot() }
                        }
                        Rectangle { height: 1; width: parent.width; color: rule }
                        MenuRow {
                            objectName: "studioSvn"; text: "SVN 设置"; enabled: hasProject
                            onClicked: { opsMenu.close(); studio.svnRequested() }
                        }
                        MenuRow {
                            objectName: "manageProjectOption"
                            text: studio.managing ? "删除当前方案" : "项目管理"
                            onClicked: {
                                opsMenu.close()
                                if (studio.managing) studio.deleteProjectRequested()
                                else studio.showProjects()
                            }
                        }
                    }
                }
                MenuPanel {
                    id: packageMenu; width: 220; x: projectOps.width-width; y: projectOps.height+5
                    property var available: (profile.components || []).map(function(c,i) {
                        return {key:i, name:c.name, app:c.app}
                    }).filter(function(c){ return c.app !== "HBuilderX" })
                    contentItem: Column {
                        MenuRow { text: "←  选择要打包的组件"; onClicked: { packageMenu.close(); opsMenu.open() } }
                        Rectangle { height: 1; width: parent.width; color: rule }
                        ListView {
                            width: parent.width; implicitHeight: Math.min(305,contentHeight)
                            clip: true; model: packageMenu.available
                            delegate: MenuRow {
                                required property var modelData
                                readonly property bool building: !!(manager.publishStates[stateKey(modelData.key)] || {}).running
                                objectName: "packageChoice" + modelData.key
                                width: ListView.view.width; text: modelData.name + (building ? " · 打包中" : "")
                                enabled: building || !(manager.initStates[stateKey(modelData.key)] || {}).running
                                onClicked: { packageMenu.close(); studio.packageComponent(modelData.key) }
                            }
                            ScrollBar.vertical: ScrollBar {}
                        }
                    }
                }
            }
        }

        Column {
            id: home
            z: composer.menuVisible ? 3 : 0
            objectName: "homeCanvas"
            visible: editorPage
            width: Math.min(chatPage ? 800 : 744, workspace.width - (workspace.width < 880 ? 78 : 124))
            anchors.horizontalCenter: parent.horizontalCenter
            y: chatPage ? workspace.height-implicitHeight-6 : Math.max(64, Math.round((workspace.height - implicitHeight) * 0.445))
            spacing: 0
            Txt {
                id: headline; objectName: "studioTitle"; visible: homePage
                text: "接下来做什么？"
                font.pixelSize: studio.low ? 27 : 30; font.weight: Font.DemiBold
                horizontalAlignment: Text.AlignHCenter; width: parent.width
                bottomPadding: studio.low ? 22 : 28
            }
            Txt {
                objectName: "serviceChangeNote"
                width: parent.width; visible: studio.serviceChanged && !tasks.busy
                text: "已切换服务，本轮会将对话上下文发给 " + models.endpoint
                font.pixelSize: 12; color: studio.softInk; bottomPadding: 7; elide: Text.ElideMiddle
            }
            RowLayout {
                objectName: "queuedFollowUp"
                width: parent.width; visible: studio.sendingHere && !!studio.queuedText; spacing: 9
                Txt {
                    text: "已排队"; font.pixelSize: 12; color: studio.softInk
                }
                Txt {
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    text: studio.queuedText.replace(/\n/g, " "); font.pixelSize: 13
                }
                FlatAction {
                    objectName: "dequeueFollowUp"; glyph: "\uE7A7"; quiet: true
                    text: "撤回"; pixels: 12; hint: "取回到输入框"
                    onClicked: { composer.text = studio.queuedText; studio.queuedText = ""; composer.focusEditor() }
                }
            }
            TaskComposer {
                id: composer
                symbolFont: studio.symbols
                width: parent.width; height: implicitHeight
                inChat: chatPage
                z: menuVisible ? 3 : 0
                skills: studio.skills
                onTextChanged: if (text === "/" || text === "／") studio.tasks.refreshSkills()
                allowFollowUp: studio.sendingHere && (studio.request.route === "auto" || studio.agent.active) && !!models.active &&
                               !studio.queuedText && !studio.agent.reviewing && !studio.stopPending
                onQueueRequested: studio.queueNext()
                placeholderText: allowFollowUp ? "输入补充要求，按 Enter 排到下一轮" : sendingHere ? "" : chatPage && !studio.projectMatches ?
                    "已找不到原项目，可查看记录或新建对话" : studio.hasProject && !models.active ?
                    "选择模型后直接描述需求。离线可用 /plan、/replace 或 /test" : models.active && studio.hasProject ?
                    (chatPage ? "继续提问或描述修改，输入 / 使用技能" : "直接描述要修改的内容，输入 / 使用技能") :
                    "描述任务或添加文档，输入 / 使用技能"
                fileLabels: studio.attachment ? studio.attachment.split("\n").map(function(path) {return path.split(/[\\/]/).pop()}) : []
                fileName: fileLabels.join("、")
                folder: studio.folder
                access: studio.agent.access; hasProject: studio.hasProject
                busy: tasks.busy
                stoppingAvailable: sendingHere
                canSubmit: !models.checking && studio.projectMatches && !!(composer.text.trim() || studio.attachment)
                paper: studio.paper; ink: studio.ink; muted: studio.softInk
                stroke: ManagerPalette.fieldLine
                hoverColor: studio.hoverFill; accent: studio.accent; dark: studio.dark
                onAttachRequested: studio.attach()
                onFolderRequested: {
                    const path = studio.agent.chooseFolder()
                    if (path) studio.folder = path
                    focusEditor()
                }
                onClearFolder: { studio.folder = ""; focusEditor() }
                onSettingsRequested: studio.configureExecution(false)
                onAccessRequested: function(mode) { studio.agent.setAccess(mode) }
                onSkillsRequested: studio.tasks.refreshSkills()
                onRemoveRequested: function(index) {
                    const files = studio.attachment.split("\n")
                    files.splice(index,1)
                    studio.attachment = files.join("\n")
                    focusEditor()
                }
                onStopRequested: studio.stopRunning()
                onSubmitRequested: studio.send()
            }
            RowLayout {
                width: parent.width
                height: chatPage ? 42 : 51
                FlatAction {
                    id: profileBtn; objectName: "projectSelector"
                    Layout.maximumWidth: home.width * (chatPage ? 0.34 : 0.52)
                    text: chatPage && !studio.projectMatches ? (studio.exchanges[0].project || "未关联项目") : studio.projectName; glyph: "\uE8B7"; trailing: "\uE70D"
                    quiet: true; pixels: 13; gap: 7; glyphSize: 15
                    hint: hasProject ? profile.root : "选择项目目录"
                    onClicked: { if (!studio.hasProject && manager.profiles.length === 1) studio.addRequested(); else projectMenu.open() }
                }
                Txt {
                    objectName: "conversationCount"
                    visible: chatPage && (exchanges.length > 0 || transcript.progressOffscreen)
                    text: transcript.progressOffscreen ? "·  已用 " + tasks.elapsedSeconds + " 秒" : "·  " + exchanges.length + " 轮"
                    color: softInk; font.pixelSize: 12
                    ToolTip.visible: chatCountHover.hovered
                    ToolTip.text: "只引用当前对话，超出长度时会优先保留最近的完整问答"
                    HoverHandler { id: chatCountHover }
                }
                Item { Layout.fillWidth: true }
                FlatAction {
                    id: localInfo
                    objectName: "localInfo"
                    Layout.maximumWidth: home.width * 0.45
                    enabled: !tasks.busy
                    glyph: models.active ? "\uE968" : "\uE7F8"; text: models.model || "本地模式"
                    trailing: "\uE70D"; glyphSize: 15; pixels: 13; gap: 7
                    quiet: true; hint: models.active ? models.model + "\n" + models.endpoint : "切换或配置 AI 模型"
                    onClicked: localMenu.open()
                    MenuPanel {
                        id: localMenu; objectName: "modelMenu"
                        x: localInfo.width-width; y: -height-6; width: 305
                        contentItem: Column {
                            spacing: 3
                            MenuRow {
                                objectName: "useLocal"
                                text: "本地模式 · 不联网"
                                selected: !models.active
                                onClicked: { localMenu.close(); if (models.active) models.select("","") }
                            }
                            ListView {
                                id: savedModels
                                width: parent.width
                                visible: count > 0
                                implicitHeight: Math.min(183, contentHeight)
                                model: models.choices
                                clip: true; boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar {}
                                delegate: MenuRow {
                                    required property int index
                                    required property var modelData
                                    objectName: "savedModel" + index
                                    width: savedModels.width
                                    text: modelData.model + (models.choices.some(function(other) {
                                        return other.id !== modelData.id && other.model === modelData.model
                                    }) ? " · " + modelData.name : "")
                                    selected: modelData.id === models.active && models.model === modelData.model
                                    ToolTip.visible: hovered
                                    ToolTip.text: modelData.name + " · " + modelData.model
                                    onClicked: { localMenu.close(); models.select(modelData.id, modelData.model) }
                                }
                            }
                            Rectangle { width: parent.width; height: 1; color: rule }
                            MenuRow {
                                objectName: "configureModel"
                                text: "配置 AI 模型…"
                                onClicked: { localMenu.close(); studio.modelsRequested() }
                            }
                        }
                    }
                }
            }
        }
        ConversationView {
            id: transcript
            visible: studio.chatPage
            width: home.width + 32; anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: topBar.bottom; anchors.topMargin: 18
            anchors.bottom: home.top; anchors.bottomMargin: 13
            symbols: studio.symbols; ink: studio.ink; muted: studio.softInk
            fill: studio.dark ? studio.fog : "#f3f3f4"; accent: studio.accent
            tasks: studio.tasks; turns: studio.exchanges
            outgoing: studio.pending; running: studio.sendingHere
            failure: studio.failure
            onProgressChanged: function(id, step) {
                studio.tasks.toggle(id, step)
                studio.exchanges = studio.tasks.conversation(studio.turnId)
            }
            onReused: function(row) { studio.useTemplate(row) }
            onContextRequested: function(x,y,message) { studio.threadMenu(studio.turnId, x, y, message) }
        }
        MenuPanel {
            id: projectMenu
            parent: studio.editorPage ? profileBtn : pageProject
            width: 276
            x: studio.editorPage ? 0 : parent.width - width
            y: parent.mapToItem(studio,0,0).y + parent.height + implicitHeight + 12 < studio.height ? parent.height + 3 : -height - 4
            contentItem: Column {
                width: parent.width
                spacing: 4
                ListView {
                    width: parent.width
                    clip: true; implicitHeight: Math.min(245,contentHeight)
                    model: hasProject || manager.profiles.length > 1 ? manager.profiles : []
                    currentIndex: manager.currentIndex
                    delegate: MenuRow {
                        required property int index
                        required property var modelData
                        objectName: "chooseProject" + index; width: ListView.view.width
                        text: modelData.name + (modelData.draft ? " · 草稿" : "")
                        selected: manager.currentIndex === index
                        onClicked: { projectMenu.close(); manager.select(index); if (homePage) composer.focusEditor() }
                    }
                    ScrollBar.vertical: ScrollBar {}
                }
                Rectangle { width: parent.width; height: 1; color: rule }
                MenuRow { text: "+  导入项目"; onClicked: { projectMenu.close(); studio.addRequested() } }
            }
        }

        Item {
            id: projectHost
            visible: studio.managing
            anchors.top: topBar.bottom; anchors.topMargin: studio.low ? 18 : 30
            anchors.bottom: parent.bottom; anchors.bottomMargin: studio.low ? 13 : 23
            width: Math.min(980, workspace.width - (workspace.width < 860 ? 50 : 86))
            anchors.horizontalCenter: parent.horizontalCenter
        }
        Flickable {
            id: mainScroll
            visible: !editorPage && !managing
            anchors.top: topBar.bottom; anchors.topMargin: 24
            anchors.bottom: parent.bottom; anchors.bottomMargin: 18
            width: Math.min(830, workspace.width-68)
            anchors.horizontalCenter: parent.horizontalCenter
            contentWidth: width
            contentHeight: Math.max(height,content.implicitHeight+5)
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar {}
            Column {
                id: content
                width: mainScroll.width - (mainScroll.contentHeight > mainScroll.height ? 12 : 0)

                Column {
                    id: archive
                    width: parent.width; visible: page === "library" || page === "history"
                    spacing: 14
                    property var results: {
                        if (!visible) return []
                        let query = search.text.trim().toLowerCase()
                        let matches = query ? new Set(tasks.matching(query)) : null
                        let rows = tasks.history.filter(function(r) {
                            return (!activeFilter || r.projectId===activeFilter) &&
                                (!matches || matches.has(r.id) || studio.titleFor(r.mode).includes(query))
                        })
                        if (page!=="library") return rows
                        let groups = new Map()
                        rows.forEach(function(r) {
                            let key = r.project ? r.projectId : ""
                            if (!groups.has(key)) groups.set(key, [])
                            groups.get(key).push(r)
                        })
                        let sorted = []
                        groups.forEach(function(group) {
                            sorted.push({heading:(group[0].project||"未关联项目")+"   ·   "+group.length+" 份资料"})
                            sorted = sorted.concat(group)
                        })
                        return sorted
                    }
                    RowLayout {
                        width: parent.width; spacing: 10
                        Field {
                            id: search; objectName: "archiveSearch"
                            Layout.fillWidth: true; implicitHeight: 38
                            placeholderText: "搜索项目、对话内容或任务类型"; placeholderTextColor: sub
                        }
                        SoftCheck {
                            visible: hasProject; checked: !!activeFilter; text: "仅当前项目"
                            onClicked: activeFilter = activeFilter ? "" : profile.id
                        }
                    }
                    Body {
                        width: parent.width
                        text: page === "history" ? "打开历史对话继续聊天，或查看本机任务进度。" :
                            "按项目查找任务清单、检查记录和协作说明。打开记录后可复用或导出。"
                    }
                    Empty {
                        visible: !archive.results.length
                        width: parent.width; topPadding: 64
                        title: search.text || activeFilter ? "没有匹配记录" : "还没有保存的任务"
                        helper: search.text || activeFilter ? "换个关键词或清除筛选后再试。" : "创建第一个任务后，就可以在这里找到它。"
                        ActionButton {
                            anchors.horizontalCenter: parent.horizontalCenter; primary: true
                            text: search.text || activeFilter ? "清除筛选" : "回到工作台"
                            onClicked: { if (search.text || activeFilter) { search.clear(); activeFilter = "" } else studio.openPage("home") }
                        }
                    }
                    Column {
                        width: parent.width; spacing: 10
                        Repeater {
                            model: archive.results
                            delegate: Item {
                                id: record
                                required property var modelData
                                required property int index
                                objectName: "archiveRow" + index
                                width: archive.width; height: modelData.heading ? 34 : 80
                                Txt {
                                    visible: !!modelData.heading; text: modelData.heading || ""; width: parent.width
                                    anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 16; font.weight: Font.DemiBold
                                }
                                Box {
                                    anchors.fill: parent; visible: !modelData.heading
                                    color: entryHot.hovered ? rail : paper
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: 17; anchors.rightMargin: 16; spacing: 15
                                        ColumnLayout {
                                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 5
                                            Txt { text: modelData.title || ""; font.pixelSize: 15; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                            Txt {
                                                text: (page === "library" ? "" : (modelData.project || "未关联项目") + "  ·  ") + (modelData.chat ? "对话 · " + modelData.count + " 轮" : studio.titleFor(modelData.mode))
                                                font.pixelSize: 13; color: sub; Layout.fillWidth: true
                                            }
                                        }
                                        Glyph {
                                            visible: !!modelData.pinned; text: "\uE718"; font.pixelSize: 14
                                            color: studio.dark ? "#83cbff" : "#3165ce"
                                        }
                                        Txt { text: modelData.created || ""; color: sub; font.pixelSize: 12 }
                                        ActionButton { text: "查看"; implicitWidth: 76; onClicked: studio.openTask(modelData.id) }
                                    }
                                    HoverHandler { id: entryHot; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { onTapped: studio.openTask(modelData.id) }
                                    TapHandler {
                                        acceptedButtons: Qt.RightButton
                                        onTapped: function(eventPoint) {
                                            studio.threadMenu(record.modelData.id,eventPoint.scenePosition.x,eventPoint.scenePosition.y,{})
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                Column {
                    width: parent.width; visible: page === "skills"; spacing: 10
                    RowLayout {
                        width: parent.width; spacing: 16
                        Body {
                            Layout.fillWidth: true
                            text: "输入 / 搜索技能，按 Tab 补全。技能只对本条消息生效。\n在技能目录下新建以技能名命名的文件夹，放入 SKILL.md 即可跨项目调用。"
                        }
                        ActionButton {
                            text: "刷新"; implicitWidth: 70; objectName: "refreshSkills"
                            onClicked: studio.tasks.refreshSkills()
                        }
                        ActionButton {
                            text: "打开技能目录"; implicitWidth: 120; objectName: "openSkills"
                            onClicked: studio.tasks.openSkills()
                        }
                    }
                    Repeater {
                        model: studio.skills
                        delegate: Box {
                            required property int index
                            required property var modelData
                            width: parent.width; height: low ? 67 : 76
                            RowLayout {
                                anchors.fill: parent; anchors.margins: 15; spacing: 14
                                Txt {
                                    text: "/" + modelData.name; font.family: "Consolas"; font.pixelSize: 15
                                    color: studio.dark ? "#89bcff" : "#285dce"; font.weight: Font.DemiBold
                                    Layout.preferredWidth: 100
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 4
                                    Txt { text: modelData.title; font.pixelSize: 14; font.weight: Font.DemiBold }
                                    Txt { text: modelData.hint; font.pixelSize: 12; color: sub; Layout.fillWidth: true }
                                }
                                ActionButton {
                                    objectName: "insertSkill_" + modelData.name; text: "插入"
                                    enabled: !tasks.busy
                                    onClicked: studio.insertSkill(modelData.name)
                                }
                            }
                        }
                    }
                }
                Column {
                    id: details
                    width: parent.width; visible: page === "detail"; spacing: 12
                    readonly property bool hasChecklist: !!(task.steps && task.steps.length)
                    RowLayout {
                        width: parent.width
                        SectionTitle { text: studio.titleFor(task.mode); Layout.fillWidth: true }
                        ActionButton { objectName: "copyTask"; text: "复制"; implicitWidth: 72; onClicked: tasks["export"](task.id,false) }
                        ActionButton {
                            objectName: "exportTask"; primary: true
                            text: task.mode === "guide" ? "导出协作说明" : "导出清单"
                            onClicked: tasks["export"](task.id,true)
                        }
                        ActionButton { objectName: "removeTask"; danger: true; text: "删除记录"; onClicked: removeDialog.open() }
                    }
                    Box {
                        width: parent.width; height: info.implicitHeight + 30
                        Column {
                            id: info; x: 17; y: 15; width: parent.width-34; spacing: 8
                            Body { width: parent.width; text: task.threadTitle || task.title || ""; color: ink; font.pixelSize: 16; font.weight: Font.DemiBold }
                            Body {
                                width: parent.width
                                text: (task.project || "未关联项目") + "   ·   " + (task.created || "") +
                                    (task.file && task.title !== task.file ? "   ·   " + task.file : "")
                            }
                            Body { visible: !!task.prompt && task.prompt !== task.title; width: parent.width; text: task.prompt || "" }
                            Txt {
                                text: task.mode === "guide" ? "组件配置" : task.mode === "inspect" ? "检查结果" : "范围说明"
                                font.weight: Font.DemiBold; font.pixelSize: 14; topPadding: 4
                            }
                            Repeater {
                                model: task.details || []
                                delegate: Body { required property string modelData; width: info.width; text: modelData }
                            }
                        }
                    }
                    RowLayout {
                        visible: details.hasChecklist
                        width: parent.width
                        SectionTitle { Layout.fillWidth: true; text: task.mode === "guide" ? "开发约定" : "任务清单" }
                        Txt { text: "已完成 " + (task.done || []).length + " / " + (task.steps || []).length; color: accent; font.pixelSize: 13 }
                    }
                    Column {
                        width: parent.width; spacing: 8
                        Repeater {
                            model: task.steps || []
                            delegate: Box {
                                id: step
                                required property int index
                                required property string modelData
                                objectName: "step" + index
                                width: parent.width; height: Math.max(52, label.implicitHeight + 24)
                                color: stepToggle.hovered ? fog : paper
                                SoftCheck {
                                    id: stepToggle
                                    anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16
                                    checked: (studio.task.done || []).indexOf(step.index) >= 0
                                    Accessible.name: step.modelData
                                    contentItem: Body {
                                        id: label
                                        leftPadding: 33
                                        text: step.modelData; color: stepToggle.checked ? sub : ink
                                        font.strikeout: stepToggle.checked; font.pixelSize: 14
                                    }
                                    onClicked: studio.task = tasks.toggle(task.id,step.index)
                                }
                            }
                        }
                    }
                    RowLayout {
                        width: parent.width
                        ActionButton { text: "搜索任务"; onClicked: studio.openPage("history") }
                        Item { Layout.fillWidth: true }
                        ActionButton {
                            objectName: "reuseTask"; enabled: !tasks.busy
                            text: task.file ? (task.steps.length ? "复用清单" : "复用回复") : "复用任务"
                            ToolTip.text: task.file ? "把已有条目带回工作台，不读取原文件" : "用当前项目重新填写这项任务"
                            ToolTip.visible: hovered; ToolTip.delay: 450
                            onClicked: studio.useTemplate(task)
                        }
                    }
                }

            }
        }

    }
    Popup {
        id: componentPopup
        objectName: "componentDialog"
        parent: Overlay.overlay; anchors.centerIn: parent
        width: Math.min(590,studio.width-64); height: Math.min(523,studio.height-60)
        modal: true; focus: true; padding: 19
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Box { radius: 18 }
        contentItem: ColumnLayout {
            id: inspector
            spacing: 10
            RowLayout {
                Layout.fillWidth: true
                SectionTitle { text: "项目组件" }
                Item { Layout.fillWidth: true }
                ActionButton {
                    objectName: "configProject"
                    text: "配置组件"
                    onClicked: studio.showProjects()
                }
                FlatAction {
                    objectName: "closeComponents"; glyph: "\uE711"; hint: "关闭"; glyphSize: 14
                    onClicked: componentPopup.close()
                }
            }
            Item {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 0
                ListView {
                    id: componentsList
                    anchors.fill: parent
                    clip: true
                    model: hasProject ? profile.components : []
                    spacing: low ? 5 : 10
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Box {
                        id: comp
                        required property int index
                        required property var modelData
                        objectName: "component" + index
                        readonly property string keyName: stateKey(index)
                        readonly property var running: manager.runStates[keyName] || {}
                        readonly property var publishing: manager.publishStates[keyName] || {}
                        readonly property var installing: manager.initStates[keyName] || {}
                        readonly property bool mobile: modelData.app === "HBuilderX"
                        readonly property bool busy: !!running.running || !!publishing.running || !!installing.running
                        readonly property bool small: height < 55 || width < 360
                        readonly property bool canRun: running.phase !== "stopping" && (!installing.running || !!running.running)
                        readonly property string stateText: publishing.running ? "正在打包" : installing.running ? "正在初始化" :
                            running.running ? (running.status || "运行中") : modelData.app || "待配置"
                        function runOrStop() {
                            if (running.running) manager.stopComponent(index)
                            else manager.startComponent(index)
                        }
                        width: componentsList.width
                        height: Math.max(58,Math.floor((componentsList.height - 4 * componentsList.spacing) / 5))
                        border.color: running.running ? ManagerPalette.success : publishing.running ? accent : stroke
                        color: compMenu.opened || compHot.hovered ? fog : paper
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: comp.small ? 10 : 14; anchors.rightMargin: comp.small ? 10 : 14
                            spacing: comp.small ? 6 : 10
                            ComponentMark { componentData: comp.modelData }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
                                Txt {
                                    text: comp.modelData.name || "未命名组件"; font.pixelSize: 15; font.weight: Font.DemiBold
                                    color: comp.small && comp.busy ? accent : ink
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                }
                                Txt {
                                    visible: !comp.small
                                    text: comp.stateText; font.pixelSize: 12
                                    color: comp.busy ? accent : sub
                                    Layout.fillWidth: true; Layout.minimumWidth: 0
                                }
                            }
                            RowLayout {
                                spacing: 5
                                CompactIconButton {
                                    objectName: "launchNow" + comp.index
                                    iconText: comp.running.running ? "■" : "▶"
                                    tipText: comp.running.running ? "停止组件" : "启动组件"
                                    success: !comp.running.running; danger: !!comp.running.running
                                    enabled: comp.canRun
                                    onClicked: comp.runOrStop()
                                }
                                CompactIconButton {
                                    objectName: "openTool" + comp.index
                                    visible: comp.width >= 325
                                    iconSource: Qt.resolvedUrl("assets/icon-open-app.svg")
                                    tipText: "打开软件"
                                    onClicked: manager.openComponent(comp.index)
                                }
                                CompactIconButton {
                                    objectName: "publishNow" + comp.index
                                    visible: !comp.mobile && comp.width >= 325
                                    iconSource: Qt.resolvedUrl("assets/icon-publish.svg")
                                    tipText: comp.publishing.running ? "查看打包进度" : "打包发布"
                                    busy: !!comp.publishing.running
                                    enabled: !comp.installing.running || !!comp.publishing.running
                                    onClicked: studio.packageComponent(comp.index)
                                }
                                CompactIconButton {
                                    objectName: "componentMore" + comp.index
                                    iconText: "···"; tipText: "组件操作"
                                    onClicked: compMenu.open()
                                }
                            }
                        }
                        HoverHandler { id: compHot; cursorShape: Qt.PointingHandCursor }
                        TapHandler { onTapped: compMenu.open() }
                        MenuPanel {
                            id: compMenu; width: 192; x: comp.width-width; y: comp.height-3
                            contentItem: Column {
                                MenuRow { text: "打开开发工具"; onClicked: { compMenu.close(); manager.openComponent(comp.index) } }
                                MenuRow {
                                    objectName: "runComponent" + comp.index
                                    text: comp.running.running ? "停止运行" : "运行组件"
                                    enabled: comp.canRun
                                    onClicked: { compMenu.close(); comp.runOrStop() }
                                }
                                MenuRow {
                                    visible: !!comp.running.status; text: "查看运行日志"
                                    onClicked: { compMenu.close(); studio.runLogRequested(comp.index) }
                                }
                                MenuRow {
                                    objectName: "publishComponent" + comp.index
                                    visible: !comp.mobile; text: comp.publishing.running ? "查看打包进度" : "打包发布"
                                    enabled: !comp.installing.running || !!comp.publishing.running
                                    onClicked: { compMenu.close(); studio.packageComponent(comp.index) }
                                }
                                MenuRow {
                                    visible: !comp.mobile && !!comp.publishing.status && !comp.publishing.running
                                    text: "查看打包日志"
                                    onClicked: { compMenu.close(); studio.publishLogRequested(comp.index) }
                                }
                                MenuRow {
                                    visible: !comp.mobile; text: "打开最新发布包"
                                    onClicked: { compMenu.close(); manager.openLatest(comp.index) }
                                }
                            }
                        }
                    }
                }
                Box {
                    anchors.fill: parent; visible: !componentsList.count
                    Empty {
                        width: parent.width-36; anchors.centerIn: parent
                        title: hasProject ? "暂无组件" : "还没有项目"
                        helper: hasProject ? "在项目管理中添加组件。" : "导入项目后，就能在这里运行和打包各个组件。"
                        ActionButton {
                            text: hasProject ? "添加组件" : "导入项目"
                            anchors.horizontalCenter: parent.horizontalCenter
                            onClicked: { componentPopup.close(); if (hasProject) studio.showProjects(); else studio.addRequested() }
                        }
                    }
                }
            }
        }
    }

    function threadMenu(key, x, y, message) {
        const record = tasks.threadInfo(key)
        if (!record.id) return
        menuRecord = record
        menuMessage = message || {}
        conversationMenu.x = Math.max(10, Math.min(x, width-conversationMenu.width-10))
        conversationMenu.y = Math.max(10, Math.min(y, height-conversationMenu.implicitHeight-10))
        conversationMenu.open()
    }
    function copyRecord(save) {
        if (menuRecord.chat) tasks.exportConversation(menuRecord.id,save)
        else tasks["export"](menuRecord.id,save)
    }
    function afterRemoval(key) {
        delete drafts["turn/" + key]
        if (task.id === key) {
            task = ({})
            if (page === "detail") openPage("history")
        }
        if (turnId !== key) return
        const visibleThread = chatPage
        restoreInput(null)
        activateEditor("")
        if (visibleThread) {
            openPage("home")
            composer.focusEditor()
        }
    }
    function removeRound() {
        const result = tasks.removeTurn(menuRecord.id, menuMessage.id)
        if (!result.ok) return
        if (!result.id) {
            afterRemoval(menuRecord.id)
            return
        }
        if (turnId !== menuRecord.id) return
        turnId = result.id
        draftKey = "turn/" + result.id
        exchanges = tasks.conversation(result.id)
        composer.focusEditor()
    }
    component ThreadAction: MenuRow {
        id: choice
        property string symbol: ""
        property bool danger: false
        property color tone: danger ? ManagerPalette.danger : studio.ink
        implicitHeight: 35
        contentItem: RowLayout {
            spacing: 10
            Glyph { text: choice.symbol; color: choice.tone; font.pixelSize: 14; Layout.preferredWidth: 16 }
            Txt { text: choice.text; color: choice.tone; font.pixelSize: 13; Layout.fillWidth: true }
        }
        Accessible.name: text
        Keys.onReturnPressed: if (enabled) clicked()
    }
    MenuPanel {
        id: conversationMenu
        objectName: "threadMenu"
        parent: Overlay.overlay; width: 205
        contentItem: Column {
            spacing: 1
            ThreadAction {
                objectName: "copySelectedText"
                visible: !!menuMessage.selection
                text: "复制选中文字"; symbol: "\uE8C8"
                onClicked: { conversationMenu.close(); tasks.copyCode(menuMessage.selection) }
            }
            ThreadAction {
                objectName: "copyMessage"
                visible: !!menuMessage.kind
                text: menuMessage.kind === "code" ? "复制代码" : menuMessage.kind === "prompt" ? "复制提问" : "复制这条回复"
                symbol: "\uE8C8"
                onClicked: {
                    conversationMenu.close()
                    if (menuMessage.kind === "reply") tasks["export"](menuMessage.id,false)
                    else if (tasks.copyCode(menuMessage.text || "")) manager.feedback("success","已复制")
                }
            }
            ThreadAction {
                objectName: "contextSaveCode"
                visible: menuMessage.kind === "code" && !!menuMessage.ready
                text: "保存文件"; symbol: "\uE896"
                onClicked: { conversationMenu.close(); tasks.saveReplyFile(menuMessage.id,menuMessage.ordinal) }
            }
            ThreadAction {
                objectName: "reusePrompt"
                visible: !!menuMessage.id
                text: "复用提问"; symbol: "\uE70F"; enabled: !tasks.busy
                onClicked: {
                    conversationMenu.close()
                    studio.useTemplate(tasks.item(menuMessage.id))
                }
            }
            Rectangle { width: parent.width; height: 1; color: rule; visible: !!menuMessage.kind }
            ThreadAction {
                objectName: "pinConversation"
                text: menuRecord.pinned ? "取消置顶" : menuRecord.chat ? "置顶对话" : "置顶任务"
                symbol: menuRecord.pinned ? "\uE77A" : "\uE718"
                onClicked: {
                    conversationMenu.close()
                    if (tasks.setPinned(menuRecord.id, !menuRecord.pinned)) {
                        tree.reveal(menuRecord.id)
                        manager.feedback("success",menuRecord.pinned ? "已取消置顶" : "已置顶到项目下")
                    }
                }
            }
            ThreadAction {
                objectName: "renameConversation"; text: "重命名"; symbol: "\uE8AC"
                onClicked: { conversationMenu.close(); renameDialog.open() }
            }
            ThreadAction {
                objectName: "copyConversation"; text: menuRecord.chat ? "复制整段对话" : "复制任务"; symbol: "\uE8C8"
                onClicked: { conversationMenu.close(); studio.copyRecord(false) }
            }
            ThreadAction {
                objectName: "exportConversation"; text: menuRecord.chat ? "导出对话" : "导出任务"; symbol: "\uE896"
                onClicked: { conversationMenu.close(); studio.copyRecord(true) }
            }
            Rectangle { width: parent.width; height: 1; color: rule }
            ThreadAction {
                objectName: "deleteRound"
                visible: !!menuMessage.id && (menuRecord.count || 0)>1
                text: "删除这轮问答"; symbol: "\uE74D"; danger: true; enabled: !tasks.busy
                onClicked: { conversationMenu.close(); removeRoundConfirm.open() }
            }
            ThreadAction {
                objectName: "deleteConversation"
                text: menuRecord.chat ? "删除整段对话" : "删除任务"; symbol: "\uE74D"; danger: true
                enabled: !tasks.busy
                onClicked: { conversationMenu.close(); deleteChat.open() }
            }
        }
    }
    Popup {
        id: renameDialog; objectName: "renameDialog"
        parent: Overlay.overlay; anchors.centerIn: parent
        modal: true; focus: true; padding: 22; width: 428
        background: Box { radius: 16 }
        function save() {
            if (nameEdit.text.trim() && tasks.renameThread(menuRecord.id, nameEdit.text)) {
                if (task.id === menuRecord.id) task = tasks.item(menuRecord.id)
                close()
            }
        }
        onOpened: {
            nameEdit.text = menuRecord.title || ""
            nameEdit.forceActiveFocus()
            nameEdit.selectAll()
        }
        contentItem: ColumnLayout {
            spacing: 15
            SectionTitle { text: menuRecord.chat ? "重命名对话" : "重命名任务" }
            Field {
                id: nameEdit; objectName: "threadNameEdit"
                Layout.fillWidth: true; implicitHeight: 38; maximumLength: 100
                selectByMouse: true
                onAccepted: if (!inputMethodComposing) renameDialog.save()
            }
            RowLayout {
                Item { Layout.fillWidth: true }
                ActionButton { text: "取消"; onClicked: renameDialog.close() }
                ActionButton {
                    objectName: "saveThreadName"; text: "保存"; primary: true; enabled: !!nameEdit.text.trim()
                    onClicked: renameDialog.save()
                }
            }
        }
    }

    component Confirm: Popup {
        id: dialog
        property string title
        property string body
        property string acceptLabel
        signal accepted()
        parent:Overlay.overlay; anchors.centerIn:parent
        modal:true; focus:true; padding:24; width:426
        closePolicy: Popup.CloseOnEscape
        background:Box { radius:20 }
        contentItem:Column {
            spacing:16
            Txt { text:dialog.title; font.bold:true; font.pixelSize:18 }
            Body { width:parent.width; text:dialog.body; maximumLineCount:12; elide:Text.ElideRight }
            RowLayout {
                width:parent.width; spacing:9
                Item { Layout.fillWidth:true }
                ActionButton { objectName:dialog.objectName+"Cancel"; text:"取消"; onClicked:dialog.close() }
                ActionButton { objectName:dialog.objectName+"Confirm"; text:dialog.acceptLabel; primary:true; onClicked:{dialog.close();dialog.accepted()} }
            }
        }
    }
    Confirm {
        id:replaceDraft; objectName:"replaceDraft"
        title:"替换尚未提交的内容？"
        body:"工作台中还有未提交的内容。继续会清除输入框中的文字和附件，原文件会保留。"
        acceptLabel:"继续"
        onAccepted:applyTemplate()
    }
    Confirm {
        id:removeDialog; objectName:"removeDialog"
        title:"删除任务记录？"; body:"这将删除本机的清单和进度。源文档与已导出的文件会保留。"
        acceptLabel:"删除记录"
        onAccepted: if (tasks.remove(task.id)) {
            openPage("history")
            task = ({})
        }
    }
    Confirm {
        id: removeRoundConfirm; objectName: "removeRound"
        title: "删除这轮问答？"
        body: "将删除本轮问答、保留的资料及专属改动备份。已写入的代码不会回退。此操作无法撤销。"
        acceptLabel: "删除本轮"
        onAccepted: studio.removeRound()
    }
    Confirm {
        id:deleteChat; objectName:"deleteChat"
        title:menuRecord.chat ? "删除整段对话？" : "删除任务记录？"
        body:"「" + (menuRecord.title||"") + "」" + (menuRecord.chat ? "中的 " + (menuRecord.count||0) + " 轮问答及保留资料" : "中的清单和进度") +
             "及专属改动备份将从本机移除。已导出的文件和写入的代码会保留。此操作无法撤销。"
        acceptLabel:menuRecord.chat ? "删除对话" : "删除任务"
        onAccepted: if (tasks.removeConversation(menuRecord.id)) studio.afterRemoval(menuRecord.id)
    }
    Confirm {
        id:executeDialog; objectName:"executeDialog"
        property string opening:(profile.components||[]).filter(function(c){return c.open}).map(function(c){return c.name}).join("、")
        property string running:(profile.components||[]).filter(function(c){return c.run}).map(function(c){return c.name}).join("、")
        title:running?"按项目配置运行":"确认运行配置"
        body:running ? "将保存并执行「"+profile.name+"」的配置。\n\n打开　"+(opening||"无")+"\n运行　"+running :
            "当前项目没有勾选要运行的组件。请先在项目管理中勾选“运行”，然后返回工作台。"
        acceptLabel:running?"确认运行":"去配置"
        onAccepted:{ if (running) manager.execute(); else projectsRequested() }
    }
}
