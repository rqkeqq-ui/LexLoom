import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl

Rectangle {
    id: screen
    required property var ui
    signal selected(string id)
    onVisibleChanged: if (visible) bridge.loadGameImages()
    color: ui.base
    property int margin: Math.round(width * 0.054)
    property int head: height>800?196:106
    MouseArea { anchors.fill: parent }
    component LabelText: Text {
        font.family: "Segoe UI"; font.pixelSize: 16; color: screen.ui.ink
        textFormat: Text.PlainText; elide: Text.ElideRight
    }
    WeaveMark { visible: screen.height>800; x: screen.margin; y: 48; width: 48; color: ui.blue }
    LabelText { visible: screen.height>800; x: screen.margin+68; y: 54; font.pixelSize: 32; font.bold: true; text: "LexLoom" }
    LabelText { x: screen.margin; y: screen.head-76; font.pixelSize: 26; font.bold: true; text: ui.t("Выберите игру") }
    LabelText { x: screen.margin; y: screen.head-32; color: ui.muted; font.pixelSize: 14
        text: ui.t("У каждой игры своя библиотека и проекты.") }
    ControlButton { x: parent.width-width-screen.margin; y: screen.head-74; width: 120; height: 36
        ui: screen.ui; text: screen.ui.t("Закрыть"); onClicked: screen.visible=false }
    Grid {
        x: screen.margin; y: screen.head+12; spacing: 16; columns: 3
        width: parent.width-x*2; height: parent.height-y-40
        Repeater {
            model: screen.visible?screen.ui.s.games:[]
            AbstractButton {
                id: tile
                required property var modelData
                objectName: "gameTile_"+modelData.id
                width: Math.floor((parent.width-32)/3); height: Math.min(228,Math.floor((parent.height-32)/3))
                text: modelData.name
                hoverEnabled: true
                ToolTip.visible: hovered && !!modelData.installPath
                ToolTip.text: modelData.installPath
                enabled: !screen.ui.s.busy
                onClicked: screen.selected(modelData.id)
                background: Rectangle {
                    radius: 12; color: tile.hovered?ui.active:ui.panel
                    border.color: tile.visualFocus || tile.modelData.id===ui.s.game ? ui.accent:ui.borderColor
                    border.width: tile.visualFocus?2:1
                }
                Image {
                    id: art; x: 2; y: 2; width: parent.width-4; height: parent.height-58
                    asynchronous: true; fillMode: sourceSize.width/sourceSize.height<1.6 ? Image.PreserveAspectCrop : Image.PreserveAspectFit; clip: true
                    sourceSize.width: 900; source: tile.modelData.cover
                    Rectangle { anchors.centerIn: parent; width: art.paintedWidth; height: art.paintedHeight; color: "#24071224"; visible: art.status===Image.Ready }
                }
                Impl.IconImage { x: 18; y: 20; width: 32; height: 32; color: ui.blue
                    visible: art.status!==Image.Ready; source: ui.ico("picture") }
                LabelText { x: 16; y: parent.height-48; width: parent.width-60; text: tile.text; font.bold: true }
                LabelText { objectName: "installStatus_"+tile.modelData.id
                    x: 16; y: parent.height-25; width: parent.width-46
                    text: ui.installStatus(tile.modelData.install); color: ui.muted; font.pixelSize: 12 }
                LabelText { x: parent.width-32; y: parent.height-45; text: tile.modelData.id===ui.s.game?"✓":"›"
                    font.pixelSize: 24; color: ui.blue }
            }
        }
    }
}
