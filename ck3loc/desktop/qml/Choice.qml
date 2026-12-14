import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl

ComboBox {
    id: field
    required property var skin
    property var formatOption: value => value
    implicitHeight: 38
    font.family: "Segoe UI"; font.pixelSize: 13
    hoverEnabled: true
    leftPadding: 12; rightPadding: 30
    background: Rectangle {
        radius: 7; color: field.skin.panel
        border.color: field.activeFocus || field.popup.visible ? field.skin.accent : field.skin.borderColor
    }
    contentItem: Text {
        text: field.displayText; font: field.font; textFormat: Text.PlainText
        color: field.enabled?field.skin.ink:field.skin.muted
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
    }
    indicator: Impl.IconImage {
        x: field.width-24; anchors.verticalCenter: parent.verticalCenter
        width: 16; height: 16; source: "icons/down.svg"; color: field.skin.muted
        rotation: field.popup.visible ? 180 : 0
    }
    delegate: ItemDelegate {
        id: option
        required property int index
        width: field.popup.availableWidth; height: 35; hoverEnabled: true
        highlighted: index===field.highlightedIndex
        background: Rectangle { radius: 6; color: option.highlighted||option.hovered?field.skin.active:"transparent" }
        contentItem: Text {
            text: field.formatOption(field.textAt(option.index)); font: field.font; textFormat: Text.PlainText
            color: option.index===field.currentIndex?field.skin.blue:field.skin.ink
            verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
        }
    }
    popup: Popup {
        y: field.height+4; width: field.width; padding: 5; margins: 8
        implicitHeight: Math.min(290,options.contentHeight+10)
        background: Rectangle {
            objectName: "choiceSurface"
            radius: 9; color: field.skin.panel; border.color: field.skin.borderColor
        }
        contentItem: ListView {
            id: options; clip: true; model: field.popup.visible?field.delegateModel:null
            currentIndex: field.highlightedIndex; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
        }
    }
}
