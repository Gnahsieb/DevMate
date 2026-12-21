pragma Singleton
import QtQuick

QtObject {
    readonly property bool digital: manager.theme === "数码宝贝"
    readonly property color bg: digital ? "#071422" : "#f7f7f8"
    readonly property color surface: digital ? "#10243A" : "#FFFFFF"
    readonly property color surface2: digital ? "#163650" : "#f3f3f4"
    readonly property color ink: digital ? "#E9F7FF" : "#182033"
    readonly property color muted: digital ? "#94BDD3" : "#696b70"
    readonly property color accent: digital ? "#18C6E7" : "#182033"
    readonly property color line: digital ? "#28536B" : "#e4e4e6"
    readonly property color rail: digital ? bg : "#f7f7f8"
    readonly property color hoverFill: digital ? surface2 : "#ececee"
    readonly property color softInk: muted
    readonly property color rule: line
    readonly property color fieldLine: digital ? line : "#dcdde1"
    readonly property color action: digital ? ink : "#182033"
    readonly property color onAction: digital ? bg : "#ffffff"
    readonly property color success: "#35B889"
    readonly property color danger: "#E25567"
    readonly property color accentText: digital ? "#062239" : "white"
    readonly property int margin: 18
    readonly property int columnGap: 18
    readonly property int rowGap: 15
}
