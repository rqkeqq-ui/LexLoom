import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
AbstractButton {
    id: b
    required property var ui
    property bool primary: false
    property bool chosen: false
    property string symbol: ""
    property bool flat: false
    property int size: 13
    hoverEnabled: true; opacity: enabled?1:0.55
    background: Rectangle {
        radius: 7; color: b.primary ? (b.hovered?"#477dcd":ui.accent) : b.hovered||b.chosen?ui.active:b.flat?"transparent":ui.panel
        border.color: b.visualFocus ? ui.accent : ui.borderColor; border.width: b.visualFocus?2:b.flat||b.primary?0:1
    }
    contentItem: Row {
        spacing: 6; leftPadding: Math.max(4,(b.width - label.implicitWidth - (pic.visible?22:0))/2)
        Impl.IconImage { id: pic; objectName: "buttonIcon"; color: b.primary?"white":b.chosen?ui.blue:ui.muted; width: 16; height: 16; visible: b.symbol!==""; source: ui.ico(b.symbol); anchors.verticalCenter: parent.verticalCenter }
        Text { id: label; height: parent.height; verticalAlignment: Text.AlignVCenter
            color: b.primary?"white":b.chosen?ui.blue:b.flat?ui.muted:ui.ink
            font.family: "Segoe UI"; font.pixelSize: b.size; font.weight: Font.DemiBold
            text: b.text; textFormat: Text.PlainText; elide: Text.ElideRight; width: Math.min(b.width-(pic.visible?28:8),implicitWidth) }
    }
}
