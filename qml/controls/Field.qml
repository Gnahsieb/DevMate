import QtQuick
import QtQuick.Controls

TextField {
    color: ManagerPalette.ink; selectionColor: ManagerPalette.accent; selectedTextColor: "white"
    font.pixelSize: 13; leftPadding: 13; rightPadding: 13
    background: Rectangle { radius: 10; color: ManagerPalette.surface; border.width: 1; border.color: parent.activeFocus ? ManagerPalette.accent : ManagerPalette.line }
}
