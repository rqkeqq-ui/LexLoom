import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ControlButton {
    id: control
    objectName: "adaptiveSettings"
    property var s: ui.s
    property var opts: s.planOptions||({})
    visible: ["openai","chatgpt","claude"].includes(s.planProvider)
    chosen: !!opts.adaptive
    text: ui.t("Автоподбор пакетов")+(chosen?" ✓":"")
    enabled: !s.planning
    onClicked: {
        const profile = bridge.batchProfile()
        context.value = opts.context_window || profile.context_window || 32768
        output.value = opts.response_tokens || profile.response_tokens || 8000
        reserve.value = opts.reserve_percent ?? profile.reserve_percent ?? 20
        rows.value = chosen?s.planBatch:(profile.batch||2000)
        workers.value = opts.workers || profile.workers || 1
        config.open()
    }
    onVisibleChanged: if (!visible) config.close()
    component NumberField: SpinBox {
        editable: true
        Layout.preferredWidth: 182
        Layout.preferredHeight: 36
    }
    component Caption: Text {
        Layout.fillWidth: true
        font.pixelSize: 14
        font.family: "Segoe UI"
        color: control.ui.ink
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }
    Popup {
        id: config
        anchors.centerIn: Overlay.overlay
        width: 490
        height: layout.implicitHeight+42
        padding: 20
        modal: true
        focus: true
        background: Rectangle { radius: 12; color: control.ui.panel; border.color: control.ui.borderColor }
        contentItem: ColumnLayout {
            id: layout
            spacing: 12
            Caption { text: control.ui.t("Автоподбор пакетов"); font.pixelSize: 19; font.bold: true }
            Caption { text: (control.s.plan||{}).model || control.s.planProvider; color: control.ui.blue; maximumLineCount: 1; elide: Text.ElideRight }
            GridLayout {
                columns: 2; columnSpacing: 12; rowSpacing: 8; Layout.fillWidth: true
                Caption { text: control.ui.t("Контекст в токенах") }
                NumberField { id: context; from: 1024; to: 10000000; stepSize: 1024 }
                Caption { text: control.ui.t("Лимит токенов на ответ") }
                NumberField { id: output; from: 1; to: 128000; stepSize: 256 }
                Caption { text: control.ui.t("Резерв") + " (%)" }
                NumberField { id: reserve; from: 0; to: 60; stepSize: 5 }
                Caption { text: control.ui.t("Строк на запрос") }
                NumberField { id: rows; from: 1; to: 10000; stepSize: 100 }
                Caption { text: control.ui.t("Одновременных запросов") }
                NumberField { id: workers; from: 1; to: control.s.workerLimit||1 }
            }
            Caption {
                text: control.ui.t("Укажите пределы модели. Размер пакета зависит от длины текста. Сохранение обновит предпросмотр без отправки запросов.")
                color: control.ui.muted
            }
            RowLayout {
                Layout.fillWidth: true
                ControlButton {
                    ui: control.ui; Layout.preferredWidth: 146; Layout.preferredHeight: 38
                    text: ui.t("Отключить"); enabled: control.chosen
                    onClicked: { config.close(); bridge.adaptivePlan(false,0,0,0,40,1) }
                }
                Item { Layout.fillWidth: true }
                ControlButton {
                    objectName: "adaptiveSave"
                    ui: control.ui; Layout.preferredWidth: 202; Layout.preferredHeight: 38
                    text: ui.t("Сохранить"); primary: true
                    onClicked: {
                        config.close()
                        bridge.adaptivePlan(true,context.value,output.value,reserve.value,rows.value,workers.value)
                    }
                }
            }
        }
    }
}
