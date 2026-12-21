import QtQuick

Rectangle {
    id: root
    required property var componentData

    readonly property string kind: {
        if (!componentData) return "generic"
        const name = String(componentData.name || "").toLowerCase()
        const path = String(componentData.path || "").replace(/\\/g, "/").toLowerCase().split("/").pop()
        const app = String(componentData.app || "").toLowerCase()
        if (/看板|kanban/.test(name) || path === "kanban") return "kanban"
        if (/手机|移动端|mobile/.test(name) || app === "hbuilderx" || path === "app") return "mobile"
        if (/后端|服务端|backend|back-end/.test(name) || path === "backend") return "backend"
        if (/service|服务/.test(name) || path === "service") return "service"
        if (/前端|frontend|front-end/.test(name) || path === "front" || app === "vs code") return "frontend"
        return app === "visual studio" ? "backend" : "generic"
    }
    readonly property color tone: {
        const palette = {backend:["#2862d8","#89b4ff"], service:["#8251d7","#c0a6ff"],
                         frontend:["#008675","#47d6bd"], mobile:["#d47121","#ffb674"],
                         kanban:["#475fc6","#9aaaff"], generic:["#64748b","#b6c7d9"]}
        return palette[kind][ManagerPalette.digital ? 1 : 0]
    }
    implicitWidth: 34; implicitHeight: 34
    radius: 10
    color: Qt.rgba(tone.r, tone.g, tone.b, ManagerPalette.digital ? 0.15 : 0.09)

    function roundedRect(ctx, x, y, w, h, r) {
        var rr = Math.min(r, w / 2, h / 2)
        ctx.beginPath()
        ctx.moveTo(x + rr, y)
        ctx.lineTo(x + w - rr, y)
        ctx.quadraticCurveTo(x + w, y, x + w, y + rr)
        ctx.lineTo(x + w, y + h - rr)
        ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h)
        ctx.lineTo(x + rr, y + h)
        ctx.quadraticCurveTo(x, y + h, x, y + h - rr)
        ctx.lineTo(x, y + rr)
        ctx.quadraticCurveTo(x, y, x + rr, y)
        ctx.closePath()
    }

    function drawBackend(ctx) {
        ctx.lineWidth = 1.8
        roundedRect(ctx, 8.8, 8.2, 16.4, 6.4, 2.2)
        ctx.stroke()
        roundedRect(ctx, 8.8, 19.4, 16.4, 6.4, 2.2)
        ctx.stroke()

        ctx.beginPath()
        ctx.arc(12.4, 11.4, 1.05, 0, Math.PI * 2)
        ctx.fill()
        ctx.beginPath()
        ctx.arc(12.4, 22.6, 1.05, 0, Math.PI * 2)
        ctx.fill()

        ctx.beginPath()
        ctx.moveTo(15.8, 11.4)
        ctx.lineTo(21.7, 11.4)
        ctx.stroke()
        ctx.beginPath()
        ctx.moveTo(15.8, 22.6)
        ctx.lineTo(21.7, 22.6)
        ctx.stroke()
    }

    function drawService(ctx) {
        var cx = 17
        var cy = 17
        ctx.lineWidth = 1.8
        ctx.beginPath()
        ctx.arc(cx, cy, 6.1, 0, Math.PI * 2)
        ctx.stroke()
        ctx.beginPath()
        ctx.arc(cx, cy, 2.2, 0, Math.PI * 2)
        ctx.stroke()

        ctx.lineWidth = 2.1
        for (var i = 0; i < 8; i++) {
            var angle = i * Math.PI / 4 + Math.PI / 8
            ctx.beginPath()
            ctx.moveTo(cx + Math.cos(angle) * 6.2, cy + Math.sin(angle) * 6.2)
            ctx.lineTo(cx + Math.cos(angle) * 8.1, cy + Math.sin(angle) * 8.1)
            ctx.stroke()
        }
    }

    function drawFrontend(ctx) {
        ctx.lineWidth = 1.8
        ctx.beginPath()
        ctx.moveTo(12.6, 10.8)
        ctx.lineTo(7.8, 17)
        ctx.lineTo(12.6, 23.2)
        ctx.stroke()

        ctx.beginPath()
        ctx.moveTo(21.4, 10.8)
        ctx.lineTo(26.2, 17)
        ctx.lineTo(21.4, 23.2)
        ctx.stroke()

        ctx.beginPath()
        ctx.moveTo(19.2, 9.4)
        ctx.lineTo(14.8, 24.6)
        ctx.stroke()
    }

    function drawMobile(ctx) {
        ctx.lineWidth = 1.8
        roundedRect(ctx, 10.8, 7.0, 12.4, 20.0, 2.8)
        ctx.stroke()

        ctx.lineWidth = 1.6
        ctx.beginPath()
        ctx.moveTo(15.3, 10.1)
        ctx.lineTo(18.7, 10.1)
        ctx.stroke()

        ctx.beginPath()
        ctx.moveTo(15.5, 23.7)
        ctx.lineTo(18.5, 23.7)
        ctx.stroke()
    }

    function drawKanban(ctx) {
        ctx.lineWidth = 1.8
        roundedRect(ctx, 6.8, 8.4, 5.2, 12.6, 1.8)
        ctx.stroke()
        roundedRect(ctx, 14.4, 8.4, 5.2, 17.4, 1.8)
        ctx.stroke()
        roundedRect(ctx, 22.0, 8.4, 5.2, 9.8, 1.8)
        ctx.stroke()

        ctx.lineWidth = 1.6
        ctx.beginPath()
        ctx.moveTo(8.1, 13.1)
        ctx.lineTo(10.7, 13.1)
        ctx.moveTo(15.7, 13.1)
        ctx.lineTo(18.3, 13.1)
        ctx.moveTo(15.7, 17.9)
        ctx.lineTo(18.3, 17.9)
        ctx.moveTo(23.3, 13.1)
        ctx.lineTo(25.9, 13.1)
        ctx.stroke()
    }

    function drawGeneric(ctx) {
        ctx.lineWidth = 1.8
        ctx.beginPath()
        ctx.moveTo(17, 8.2)
        ctx.lineTo(25.8, 17)
        ctx.lineTo(17, 25.8)
        ctx.lineTo(8.2, 17)
        ctx.closePath()
        ctx.stroke()

        ctx.beginPath()
        ctx.arc(17, 17, 1.35, 0, Math.PI * 2)
        ctx.fill()
    }

    Canvas {
        id: canvas
        anchors.fill: parent
        antialiasing: true
        Connections {
            target: root
            function onKindChanged() { canvas.requestPaint() }
            function onToneChanged() { canvas.requestPaint() }
        }
        onPaint: {
            const ctx = getContext("2d")
            ctx.reset()
            ctx.scale(width/34, height/34)
            ctx.lineWidth = 1.8
            ctx.lineCap = "round"
            ctx.lineJoin = "round"
            ctx.strokeStyle = root.tone
            ctx.fillStyle = root.tone
            switch (root.kind) {
            case "backend": root.drawBackend(ctx); break
            case "service": root.drawService(ctx); break
            case "frontend": root.drawFrontend(ctx); break
            case "mobile": root.drawMobile(ctx); break
            case "kanban": root.drawKanban(ctx); break
            default: root.drawGeneric(ctx)
            }
        }
    }
}
