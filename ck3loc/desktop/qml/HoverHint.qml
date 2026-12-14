import QtQuick
import QtQuick.Controls.Basic

Loader {
    id: hint
    required property var skin
    required property string label
    required property bool hovered
    active: hovered && visible && label.length>0
    sourceComponent: ToolTip {
        id: bubble
        parent: hint.parent
        visible: hint.active
        delay: 500; timeout: 5000
        margins: 8; padding: 9
        y: parent ? parent.height+6 : 0
        width: Math.min(390,implicitWidth)
        text: hint.label
        contentItem: Text {
            text: bubble.text; textFormat: Text.PlainText
            color: hint.skin.ink; font.family: "Segoe UI"; font.pixelSize: 13
            wrapMode: Text.Wrap; maximumLineCount: 6; elide: Text.ElideRight
        }
        background: Rectangle {
            objectName: "hintSurface"
            radius: 8; color: hint.skin.panel; border.color: hint.skin.borderColor
        }
    }
}
