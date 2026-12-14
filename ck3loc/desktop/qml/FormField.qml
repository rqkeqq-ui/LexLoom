import QtQuick
import QtQuick.Controls.Basic
TextField {
    id: field
    required property var skin
    implicitHeight: 38; leftPadding: 12; rightPadding: 12
    font.family: "Segoe UI"; font.pixelSize: 14
    selectByMouse: true; color: skin.ink; placeholderTextColor: skin.muted
    background: Rectangle {
        radius: 7; color: field.skin.panel
        border.color: field.activeFocus?field.skin.accent:field.skin.borderColor
    }
}
