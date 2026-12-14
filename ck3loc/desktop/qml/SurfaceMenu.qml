import QtQuick
import QtQuick.Controls.Basic

Menu {
    id: popup
    required property var skin
    // Keep the popup open through the press on its trigger. The release toggles it once.
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    function toggleMenu() { if (visible) close(); else open() }
    padding: 6
    margins: 8
    width: 252
    spacing: 2
    overlap: 0
    background: Rectangle {
        objectName: "menuSurface"
        radius: 11
        color: popup.skin.panel
        border.color: popup.skin.borderColor
        Rectangle {
            z: -1; x: -2; y: 1; width: parent.width+4; height: parent.height+3
            color: "transparent"; radius: 12; border.width: 2; border.color: "#10152439"
        }
    }
}
