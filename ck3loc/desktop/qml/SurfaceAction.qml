import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl

MenuItem {
    id: action
    required property var skin
    property string symbol: ""
    implicitHeight: 36
    height: visible ? implicitHeight : 0
    leftPadding: 12; rightPadding: 8
    hoverEnabled: true
    indicator: null
    background: Rectangle {
        radius: 7
        color: action.checked || action.highlighted || action.hovered ? action.skin.active : "transparent"
    }
    contentItem: Item {
        implicitWidth: caption.implicitWidth+26; implicitHeight: 34
        Text {
            id: caption; x: action.symbol?26:0; width: parent.width-20-x; anchors.verticalCenter: parent.verticalCenter
            text: action.text; textFormat: Text.PlainText
            font.family: "Segoe UI"; font.pixelSize: 13; elide: Text.ElideRight
            color: !action.enabled?action.skin.muted:action.checked?action.skin.blue:action.skin.ink
            font.weight: action.checked?Font.DemiBold:Font.Normal
        }
        Impl.IconImage {
            visible: !!action.symbol; anchors.verticalCenter: parent.verticalCenter; width: 16; height: 16
            source: action.skin.ico(action.symbol); color: action.skin.blue
        }
        Text {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            color: action.skin.blue; text: action.checked?"✓":""; font.pixelSize: 15
        }
    }
}
