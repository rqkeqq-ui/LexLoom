import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Controls.impl as Impl

Popup {
    id: pop
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    required property var ui
    width: 346; height: Math.min(524,ui.height-194)
    padding: 14; margins: 8; focus: true
    property string expanded: "status"
    property var groups: ui.s.filterChoices||({})
    property var captions: ({type:"Тип записи",source:"Установка",status:"Состояние",issue:"Диагностика",visibility:"Видимость",
        mod:"Моды",patch:"Русификаторы",steam:"Steam",local:"Локальные",none:"Без перевода",partial:"Неполные",
        full:"Переведены",technical:"Не требуют перевода",unknown:"Ещё не подсчитаны",clean:"Без замечаний",
        placeholder:"Заглушки",stale:"Устаревшие",errors:"Ошибки",shown:"В библиотеке",hidden:"Скрытые"})
    background: Rectangle { objectName:"filtersSurface"; radius: 11; color: pop.ui.panel; border.color: pop.ui.borderColor }
    component Label: Text {
        color: pop.ui.ink; font.family: "Segoe UI"; font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter
    }
    ColumnLayout {
        anchors.fill: parent; spacing: 6
        RowLayout {
            Label { text: ui.t("Фильтры модов"); font.weight: Font.DemiBold; font.pixelSize: 15; Layout.fillWidth: true }
            ControlButton { ui: pop.ui; text: ui.t("Сбросить"); flat: true; Layout.preferredWidth: 90; Layout.preferredHeight: 30
                onClicked: bridge.installation("") }
        }
        ScrollView {
            id: scroll; clip: true; Layout.fillHeight: true; Layout.fillWidth: true
            contentWidth: availableWidth
            Column {
                width: scroll.availableWidth
                Repeater {
                    model: ["type","source","status","issue","visibility"]
                    Column {
                        id: group
                        required property string modelData
                        required property int index
                        property var choices: pop.groups[modelData]||[]
                        property var selected: (ui.s.filters||{})[modelData]||(modelData==="visibility"?["shown"]:choices)
                        width: parent.width
                        Rectangle { width: parent.width; height: 1; color: ui.borderColor }
                        AbstractButton {
                            width: parent.width; height: 39; hoverEnabled: true
                            onClicked: pop.expanded=pop.expanded===group.modelData?"":group.modelData
                            background: Rectangle { radius: 6; color: parent.hovered?ui.ghost:"transparent" }
                            contentItem: Item {
                                Impl.IconImage { x: 5; y: 12; width: 15; height: 15; color: ui.muted
                                    source: ui.ico(["library","folder","partial","diagnostics","all"][group.index]) }
                                Label { x: 28; height: parent.height; text: ui.t(pop.captions[group.modelData]); font.weight: Font.DemiBold }
                                Label { anchors.right: parent.right; anchors.rightMargin: 8; height: parent.height; color: ui.blue
                                    text: group.selected.length+" / "+group.choices.length+(pop.expanded===group.modelData?"    ⌄":"    ›") }
                            }
                        }
                        Column {
                            width: parent.width; visible: pop.expanded===group.modelData
                            Repeater {
                                model: group.choices
                                Row {
                                    required property string modelData
                                    width: parent.width; height: 30
                                    ControlButton {
                                        ui: pop.ui; height: 28; width: parent.width-76; flat: true
                                        chosen: group.selected.includes(modelData)
                                        text: (chosen?"✓  ":"○  ")+ui.t(pop.captions[modelData])
                                        onClicked: bridge.filterGroup(group.modelData,chosen?group.selected.filter(v=>v!==modelData):group.selected.concat([modelData]))
                                    }
                                    ControlButton { ui: pop.ui; flat: true; text: ui.t("Только"); width: 74; height: 28
                                        onClicked: bridge.filterGroup(group.modelData,[modelData]) }
                                }
                            }
                        }
                    }
                }
            }
        }
        RowLayout {
            Label { text: ui.t("Показано")+"  "+ui.num(ui.progress.visible); Layout.fillWidth: true; color: ui.muted }
            ControlButton { ui: pop.ui; text: ui.t("Готово"); primary: true; Layout.preferredWidth: 110; Layout.preferredHeight: 34; onClicked: pop.close() }
        }
    }
}
