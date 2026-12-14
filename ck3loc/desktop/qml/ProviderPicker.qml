import QtQuick
import QtQuick.Controls.Basic

Popup {
    id: picker
    required property var ui
    property var groups: [
        {title:"LLM через API", keys:["openai","claude"]},
        {title:"Встроенные переводчики (бесплатно)", keys:["google_free","bing_free","google_web_free","yandex_free","alibaba_free"]},
        {title:"Переводчики со своим API", keys:["google","deepl","yandex"]},
        {title:"Подписка ChatGPT", keys:["chatgpt"]},
        {title:"Обмен файлами", keys:["external_llm"]}
    ]
    property var currentGroup: groups.find(g=>g.keys.includes(ui.s.planProvider))
    objectName: "providerPicker"
    anchors.centerIn: Overlay.overlay
    width: Math.min(712,ui.width-32); height: Math.min(categories.implicitHeight+106,ui.height-24)
    modal: true; focus: true; padding: 22
    Overlay.modal: Rectangle { color: "#550e1523" }
    background: Rectangle { color: ui.panel; border.color: ui.borderColor; radius: 13 }
    contentItem: Column {
        spacing: 16
        Item {
            width: parent.width; height: 44
            Text { text: ui.t("Способ перевода"); font.family: "Segoe UI"; font.pixelSize: 19; font.bold: true; color: ui.ink }
            Text { y: 27; text: ui.t("Выберите категорию и сервис"); font.pixelSize: 13; color: ui.muted }
            ControlButton { ui: picker.ui; anchors.right: parent.right; text: "×"; size: 22; width: 34; height: 34; onClicked: picker.close() }
        }
        ScrollView {
            objectName: "methodList"; width: parent.width; height: parent.height-60; contentWidth: availableWidth; contentHeight: categories.implicitHeight; clip: true
            Column {
                id: categories; width: parent.width; spacing: 10
                Repeater {
                    model: picker.groups
                    Rectangle {
                        id: group
                        required property var modelData
                        width: parent.width; height: choices.height+64
                        color: modelData===picker.currentGroup?ui.ghost:ui.panel; border.color: ui.borderColor; radius: 10
                        Text { x: 16; y: 12; color: ui.ink; font.family: "Segoe UI"; font.pixelSize: 15; font.weight: Font.DemiBold; text: ui.t(group.modelData.title) }
                        Flow {
                            id: choices
                            x: 16; y: 44; width: parent.width-32; spacing: 8
                            Repeater {
                                model: group.modelData.keys.filter(k=>ui.s.providers.includes(k))
                                ControlButton {
                                    required property string modelData
                                    ui: picker.ui; text: picker.ui.providerTitle(modelData)
                                    width: 187; height: 35; chosen: modelData===picker.ui.s.planProvider
                                    onClicked: {
                                        picker.close()
                                        bridge.replan(ui.s.planScope,modelData,ui.s.planBatch)
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
