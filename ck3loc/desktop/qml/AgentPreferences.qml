import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Popup {
    id: dialog
    required property var ui
    objectName: "agentPreferences"
    anchors.centerIn: Overlay.overlay
    width: Math.min(640,ui.width-32)
    height: Math.min(526,ui.height-24)
    padding: 20
    modal: true
    focus: true
    property var presets: bridge.agentPresets()
    background: Rectangle { radius: 12; color: dialog.ui.panel; border.color: dialog.ui.borderColor }
    onAboutToShow: {
        const p=bridge.agentPreferences()
        mode.currentIndex=presets.findIndex(v=>v.mode===p.mode)
        cap.value=p.max_rows
        workers.value=p.parallelism
        context.value=p.context_window
        output.value=p.response_tokens
        reserve.value=p.reserve_percent
        calibrate.checked=p.calibrate
        duplicates.checked=p.deduplicate
        drafts.checked=p.reuse_drafts
    }
    component Caption: Text {
        Layout.fillWidth: true
        font.family: "Segoe UI"; font.pixelSize: 14
        color: dialog.ui.ink
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
    }
    component Field: SpinBox {
        editable: true
        Layout.preferredWidth: 232
        Layout.preferredHeight: 34
    }
    component SwitchButton: ControlButton {
        ui: dialog.ui
        checkable: true
        chosen: checked
        Layout.fillWidth: true
        Layout.preferredWidth: 200
        Layout.preferredHeight: 35
        property string title
        symbol: checked?"check":""
        text: ui.t(title)
    }
    contentItem: ColumnLayout {
            id: content
            spacing: 10
            Caption { font.pixelSize: 19; font.bold: true; text: ui.t("Очередь переводов")+"    MCP" }
            Caption { color: ui.muted; text: ui.t("Для новых очередей. Параметры запроса агента имеют приоритет.") }
            GridLayout {
                columns: 2; columnSpacing: 12; rowSpacing: 6; Layout.fillWidth: true
                Caption { text: ui.t("Режим") }
                Choice {
                    id: mode; skin: dialog.ui; objectName: "agentMode"
                    Layout.preferredWidth: 232; Layout.preferredHeight: 35
                    model: dialog.presets.map((v,i)=>ui.t(["Экономичный","Сбалансированный","Скорость","Турбо","Максимум"][i])+"  ("+v.workers+")")
                    onActivated: index => {
                        cap.value=dialog.presets[index].rows
                        workers.value=dialog.presets[index].workers
                        duplicates.checked=true
                        calibrate.checked=true
                    }
                }
                Caption { text: ui.t("Строк на запрос") }
                Field { id: cap; objectName: "agentRows"; from: 1; to: 10000; stepSize: 10 }
                Caption { text: ui.t("Одновременных запросов") }
                Field { id: workers; objectName: "agentWorkers"; from: 1; to: 64 }
                Caption { text: ui.t("Контекст в токенах") }
                Field { id: context; from: 1024; to: 10000000; stepSize: 1024 }
                Caption { text: ui.t("Лимит токенов на ответ") }
                Field { id: output; from: 1; to: 128000; stepSize: 256 }
                Caption { text: ui.t("Резерв")+" (%)" }
                Field { id: reserve; from: 0; to: 60; stepSize: 5 }
            }
            RowLayout {
                SwitchButton { id: calibrate; title: "Автоподбор пакетов"; objectName: "agentAuto" }
                SwitchButton { id: duplicates; title: "Объединять повторы"; objectName: "agentDedup" }
            }
            SwitchButton { id: drafts; title: "Использовать совпадающие черновики LLM"; objectName: "agentDrafts" }
            RowLayout {
                Layout.fillWidth: true
                ControlButton { ui: dialog.ui; text: ui.t("Отмена"); Layout.preferredWidth: 140; Layout.preferredHeight: 38; onClicked: dialog.close() }
                Item { Layout.fillWidth: true }
                ControlButton {
                    objectName: "agentSave"
                    ui: dialog.ui; text: ui.t("Сохранить"); primary: true
                    Layout.preferredWidth: 180; Layout.preferredHeight: 38
                    onClicked: {
                        bridge.saveAgentPreferences({mode:dialog.presets[mode.currentIndex].mode,max_rows:cap.value,
                            parallelism:workers.value,context_window:context.value,response_tokens:output.value,
                            reserve_percent:reserve.value,calibrate:calibrate.checked,
                            deduplicate:duplicates.checked,reuse_drafts:drafts.checked})
                        dialog.close()
                    }
                }
            }
    }
}
