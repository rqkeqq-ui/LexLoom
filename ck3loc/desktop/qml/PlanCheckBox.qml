import QtQuick
import QtQuick.Controls.Basic

CheckBox {
    id: checkbox
    required property var ui
    padding: 0; height: 24
    indicator: Rectangle {
        width: 16; height: 16; radius: 4; anchors.verticalCenter: parent.verticalCenter
        color: checkbox.checked?checkbox.ui.accent:checkbox.ui.panel
        border.color: checkbox.checked?checkbox.ui.accent:checkbox.ui.muted
        Text { anchors.centerIn: parent; color: "white"; text: checkbox.checked?"✓":"" }
    }
    contentItem: Text { leftPadding: 22; text: checkbox.text; font.family: "Segoe UI"; font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter; color: checkbox.ui.ink }
}
