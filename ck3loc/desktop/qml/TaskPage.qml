import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: view
    required property var ui
    objectName: "taskPanel"
    color: d.kind==="export"?"#550e1523":ui.base
    property var d: tasks.data
    onDChanged: {
        if (d.mid===undefined && nextDraft) {
            nextDraft.draftIndex=0
        }
    }
    property var titles: ({reviewAgent:"Входящие MCP",reviewQuick:"Перевод", reviewBulk:"Массовый перевод", draft:"Проверка черновика",
        removeServiceFiles:"Обновление файлов игры", restoreServiceFiles:"Возврат файлов игры",
        reviewSaved:"Черновик", write:"План записи", verify:"Проверка файлов", export:"Экспорт",
        importMany:"Импорт из нескольких модов", import:"Импорт переводов", remove:"Удаление непроверенных переводов"})
    property var actions: ({acceptAgent:"Создать черновики",start:"Запустить перевод", apply:"Применить выбранные", write:"Записать в игру",
        removeServiceFiles:"Обновить файлы игры", restoreServiceFiles:"Вернуть файлы из копии",
        export:"Выбрать папку и выгрузить", import:"Создать черновик", remove:"Удалить выбранные",
        restore:"Восстановить перевод"})
    property bool selection: d.kind==="draft" || d.kind==="remove" || d.action==="restore"
    readonly property bool removalFiles: d.kind==="removeServiceFiles" || d.kind==="restoreServiceFiles"
    property bool busy: ui.s.busy
    readonly property var fileStates: ({ok:"Совпадает", missing:"Файл отсутствует", modified:"Изменён"})
    component LabelText: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: view.ui.ink
        elide: Text.ElideRight; textFormat: Text.PlainText
    }
    component Btn: ControlButton {
        ui: view.ui; Layout.preferredHeight: 38; Layout.preferredWidth: 134
        enabled: !view.busy
    }
    MouseArea { anchors.fill: parent; visible: d.kind==="export" }
    ExportSheet { ui: view.ui; visible: d.kind==="export"; anchors.centerIn: parent }
    ColumnLayout {
        visible: d.kind!=="export"
        anchors.fill: parent; anchors.margins: 24; spacing: 16
        RowLayout {
            Btn { objectName: d.stopping?"minimizeTranslation":d.kind==="export"?"":"taskBack"
                text: ui.t(d.stopping?"Свернуть":"Назад"); symbol: d.stopping?"down":"back"
                enabled: !view.busy || !!d.stopping; onClicked: d.stopping?tasks.minimize():ui.home() }
            LabelText { text: ui.t(view.titles[d.kind] || ""); font.pixelSize: 22; font.weight: Font.DemiBold }
            LabelText { text: d.name || ""; Layout.fillWidth: true; color: ui.muted }
            LabelText { text: ui.num(d.total)+"    "+ui.languageTitle(ui.s.source)+" → "+ui.languageTitle(ui.s.target); color: ui.blue }
        }
        RowLayout {
            visible: view.selection
            Btn { text: ui.t("Выбрать все"); onClicked: tasks.select("all",0) }
            Btn { text: ui.t("Снять выбор"); onClicked: tasks.select("none",0) }
            LabelText { text: ui.t("Выбрано")+"  "+d.selected; Layout.fillWidth: true }
            Btn {
                id: nextDraft; property int draftIndex: 0
                visible: d.drafts>1; text: ui.t("Следующий мод")
                onClicked: { draftIndex=(draftIndex+1)%d.drafts; tasks.select("draft",draftIndex) }
            }
            Btn { visible: !!d.resume; text: ui.t("Продолжить"); onClicked: tasks.perform("resume") }
        }
        Btn { visible: d.kind==="import" || d.kind==="importMany"; text: ui.t("Выбрать файлы"); onClicked: tasks.perform("pick") }
        LabelText {
            Layout.fillWidth: true; visible: !!d.provider
            text: [ui.providerTitle(d.provider),d.model,d.provider==="external_llm"?ui.t("Частей")+"  "+d.parts:ui.t("Строк в запросе")+"  "+d.batch,d.job].filter(Boolean).join("    ")
            color: ui.muted
        }
        RowLayout {
            visible: !!d.stopping; Layout.fillWidth: true
            LabelText { objectName:"taskProgress"; text: d.runTotal ? ui.t("Обработано")+"  "+ui.num(d.done)+" / "+ui.num(d.runTotal) : ui.t("Подготовка…") }
            Rectangle {
                Layout.fillWidth:true; height:6; radius:3; color:ui.borderColor
                Rectangle { width:d.runTotal ? parent.width*Math.min(1,d.done/d.runTotal) : 0; height:6; radius:3; color:ui.blue }
            }
        }
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; color: ui.panel; border.color: ui.borderColor; radius: 10
            ListView {
                id: list; anchors.fill: parent; anchors.margins: 3; clip: true
                model: d.rows || []
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: list.width; height: details.implicitHeight+26
                    color: modelData.selected ? ui.active : hit.containsMouse ? ui.ghost : "transparent"
                    ColumnLayout {
                        id: details; x: 16; y: 12; width: parent.width-38
                        RowLayout {
                            LabelText {
                                Layout.fillWidth: true; font.weight: Font.DemiBold
                                text: (modelData.selectable?(modelData.selected?"☑   ":"☐   "):"")+(modelData.mid ? modelData.mid+"   /   ":"")+modelData.key
                            }
                            LabelText {
                                Layout.maximumWidth: details.width*0.5
                                text: ui.t(d.kind==="verify" ? view.fileStates[modelData.status] || modelData.status : modelData.status)
                                color: view.removalFiles && modelData.status==="Удаление" ? ui.red : ui.blue
                            }
                        }
                        LabelText { Layout.fillWidth: true; wrapMode: view.removalFiles ? Text.WrapAnywhere : Text.Wrap; text: modelData.source; visible: !!text; color: ui.muted }
                        LabelText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.before||""; visible: !!text; color: ui.amber }
                        LabelText { Layout.fillWidth: true; wrapMode: Text.Wrap; text: modelData.after||""; visible: !!text; color: ui.green }
                    }
                    Rectangle { width: parent.width; height: 1; color: ui.borderColor; anchors.bottom: parent.bottom }
                    MouseArea { id: hit; anchors.fill: parent; enabled: modelData.selectable && !view.busy; hoverEnabled: true; onClicked: tasks.select("toggle",index) }
                }
            }
            LabelText { anchors.centerIn: parent; visible: !list.count && !d.stopping; text: ui.t(view.busy?"Загрузка…":"Нет данных"); color: ui.muted }

        }
        LabelText {
            Layout.fillWidth: true; visible: view.removalFiles && !!d.removed
            text: ui.t("Изменено")+"  "+ui.num(d.removed || 0)+"    "+ui.t("Конфликты")+"  "+ui.num(d.conflicts || 0)
            color: d.conflicts ? ui.amber : ui.muted
        }
        LabelText {
            Layout.fillWidth: true; visible: !!text; wrapMode: Text.Wrap
            text: view.removalFiles ? ui.t(d.error || d.message || "") : d.error || d.message || (d.kind==="remove" ? ui.t("Только непроверенные Google, DeepL и Яндекс. Файлы игры останутся без изменений.") : "")
            color: d.error?ui.red:ui.muted
        }
        RowLayout {
            Btn { text: "‹"; Layout.preferredWidth: 42; enabled: !view.busy && d.page>0; onClicked: tasks.select("page",d.page-1) }
            LabelText { text: (d.page+1)+" / "+d.pages }
            Btn { text: "›"; Layout.preferredWidth: 42; enabled: !view.busy && d.page+1<d.pages; onClicked: tasks.select("page",d.page+1) }
            Item { Layout.fillWidth: true }
            Btn { visible: !!d.stopping && view.busy; text: ui.t("Остановить"); enabled: true; onClicked: tasks.perform("stop") }
            Btn {
                objectName: d.action==="restore" ? "taskRestore" : d.action==="remove" ? "taskRemove" : view.removalFiles ? "confirmRemovalFiles" : ""
                primary: true; Layout.preferredWidth: 224; visible: !!d.action && !d.stopping
                text: d.action==="export" && d.reuse?ui.t("Экспорт")+" + "+ui.t("Черновики"):
                      d.action==="start" && (d.provider==="glossary" || d.provider==="external_llm")?
                      ui.t("Создать черновики"):ui.t(view.actions[d.action]||"")
                enabled: !view.busy && (!view.selection || d.selected>0)
                onClicked: tasks.perform(d.action)
            }
        }
    }
}
