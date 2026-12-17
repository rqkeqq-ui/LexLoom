import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: view
    required property var ui
    objectName: "recordsPage"
    property var s: ui.s
    property string section: s.section || ""
    property var groups: [
        ["Задания и история","jobs","actions","inbox"],
        ["Глоссарий и память переводов","glossary","derived","candidates","memory"],
        ["Папки и источники","sources","playsets"],
        ["Поиск русификатора","links"],
        ["Поиск по библиотеке","search"],
        ["Состояние баз","storage"],
        ["Уведомления","events"]]
    property var schemas: ({
        undo:["Отмена применения","selected","key","source_text","previous","replacement","blocked"],
        drafts:["Результаты задания","mod_id","key","source_text","target_text","applied","provider","model","error"],
        changes:["Изменения","mod_id","key","previous","replacement","kind","undone"],
        jobs:["Задания","id","mod_id","provider","model","drafts","state","created_at"],
        inbox:["Входящие MCP","id","changes","count","created_at"],
        actions:["История операций","id","mod_id","kind","created_at","changes","undone"],
        search:["Определения","key","text","target","mod_name","file","line","origin","status"],
        glossary:["Глоссарий","source_term","target_term","mode","level","mod_id","origin","note"],
        derived:["Из модов","source","target","mod_id","key","origin"],
        candidates:["Предложения","source","target","mod_id","key","origin","confidence","status"],
        memory:["Память переводов","source_text","target_text","mod_id","key","provider","approved","origin_kind","method"],
        storage:["Хранилища и индекс","table","count","schema"],
        sources:["Источники","kind","path","game"],
        links:["Моды с переводом","mod_name","mod_id","covered","total","additional","confidence"],
        playsets:["Плейсеты","name","active","enabled","total","id"],
        events:["Все события","number","message"]})
    property var labels: ({
        selected:"Выбрано",blocked:"Поздняя правка",
        applied:"Применено",error:"Ошибка",previous:section==="undo"?"Сейчас":"До",replacement:section==="undo"?"Будет":"После",
        id:"ID",mod_id:"Мод",provider:"Провайдер",model:"Модель",drafts:"Черновики",state:"Состояние",
        created_at:"Создано",kind:"Тип",changes:"Строк",undone:"Отменено",key:"Ключ",text:"Оригинал",
        target:"Перевод",mod_name:"Мод",file:"Файл",line:"Строка",origin:"Источник",status:"Статус",
        source_term:"Термин",target_term:"Перевод",mode:"Режим",level:"Область",note:"Примечание",
        source:"Исходник",confidence:"Уверенность",source_text:"Оригинал",target_text:"Перевод",
        approved:"Утверждено",origin_kind:"Происхождение",method:"Метод",table:"Хранилище",count:"Записей",
        schema:"Версия схемы",path:"Путь",game:"Игра",name:"Название",active:"Активен",enabled:"Включено",
        total:section==="links"?"Исходных ключей":"Всего модов",number:"№",message:"Событие",
        covered:"Совпадения",additional:"Новых ключей"})
    property var fields: (schemas[section]||[""]).slice(1)
    property var group: ["drafts","changes","undo"].includes(section)?groups[0]:(groups.find(g=>g.includes(section))||[""])
    property var current: (s.continuous?list.currentItem?.modelData:s.records[list.currentIndex])||({})
    property bool term: group.includes("glossary")
    property bool hasLink: section!=="links" && (!!current.mod_id || section==="playsets")
    property bool confirmDiscard: false
    function focusSearch() { search.forceActiveFocus(); search.selectAll() }
    function run(i) { if (visible && section) bridge.listRecords(section,search.text,i) }
    function cell(r,k) {
        let v = r[k]
        if (section==="undo" && k==="selected") return r.blocked?"—":v?"☑":"☐"
        if (section==="undo" && k==="blocked") return ui.t(v?"Да":"Нет")
        if (v===undefined || v===null || v==="") return "—"
        if (k==="created_at") return ui.formatDate(v)+" "+String(v).slice(11,16)
        if (k==="mode") return ui.t(({preferred:"Предпочтительный",required:"Обязательный",forbidden:"Не переводить"})[v]||v)
        if (k==="state") return ui.historyLabel(v)
        if (["active","approved","undone","applied"].includes(k)) return ui.t(v?"Да":"Нет")
        if (k==="provider" && v==="external_llm" && r.method==="mcp") return "LLM / MCP"
        if (k==="provider" && v==="external_llm" && r.method==="file") return "LLM / "+ui.t("Файл")
        if (["provider","origin","origin_kind"].includes(k)) return ui.providerTitle(v)
        return String(v)
    }
    function weight(k) {
        if (["message","path"].includes(k)) return 4
        if (["text","source_text","target_text","target","source_term","target_term"].includes(k)) return 1.65
        if (["line","number"].includes(k)) return 0.6
        return 1
    }
    onSectionChanged: {
        confirmDiscard=false
        delay.stop()
        search.text=s.recordQuery||""
        if (section==="search") focusSearch()
    }
    Timer { id: delay; interval: 300; onTriggered: view.run(0) }
    TermTransfer { id: transfer; ui: view.ui }
    onVisibleChanged: if (!visible && transfer.visible) transfer.close()
    component Caption: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        elide: Text.ElideRight; textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
    }
    component Btn: ControlButton { ui: view.ui; height: 36; width: 178 }
    component Panel: Rectangle { radius: 12; color: view.ui.panel; border.color: view.ui.borderColor }
    component TableRow: Row {
        id: row
        property var record: ({})
        property bool heading: false
        property real sum: view.fields.reduce((a,k)=>a+view.weight(k),0)||1
        Repeater {
            model: view.fields
            Caption {
                required property string modelData
                required property int index
                width: row.width*view.weight(modelData)/row.sum; leftPadding: 10; rightPadding: 6
                height: row.height; font.pixelSize: row.heading?12:13
                color: row.heading?ui.muted:index===0?ui.blue:ui.ink
                text: row.heading ? ui.t(view.labels[modelData]) : view.cell(row.record,modelData)
                HoverHint { skin: view.ui; hovered: hover.hovered && parent.truncated; label: parent.text }
                HoverHandler { id: hover }
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: view.height<700?10:20
        spacing: view.height<700?6:14
        RowLayout {
            Layout.fillWidth: true
            Column {
                Layout.fillWidth: true; spacing: 6
                Caption { text: ui.t(view.group[0])+(s.historyMod?"    "+s.historyMod:section==="links"?"    "+s.active:""); font.pixelSize: 23; font.bold: true }
                Caption {
                    text: s.gameName+"      "+ui.languageTitle(s.source)+"  →  "+ui.languageTitle(s.target)+"      "+(s.setName && section==="search"?s.setName:section==="storage"?ui.t("Все пары языков"):ui.t("Локальные данные"))
                    color: ui.muted
                }
            }
            Btn { objectName: "glossaryBatch"; visible: view.term; symbol: "book"; text: ui.t("По глоссарию")
                Layout.preferredWidth: 190; Layout.preferredHeight: 40; onClicked: ui.cmd("glossaryBatch") }
            Btn {
                primary: true; Layout.preferredWidth: 222; Layout.preferredHeight: 40
                text: ui.t(section==="sources"?"Сменить путь":section==="undo"?"Отмена":view.term?"Добавить термин":"Обновить")
                onClicked: {
                    if (section==="sources") ui.cmd("folder")
                    else if (section==="undo") ui.cmd("changes")
                    else if (view.term) { ui.cmd("editGlossary"); edit.start({}) }
                    else view.run(0)
                }
            }
        }
        Row {
            spacing: 4
            Repeater {
                model: view.group.slice(1)
                Btn {
                    required property string modelData
                    symbol: ({glossary:"book",derived:"layers",candidates:"idea",memory:"history"})[modelData]||""
                    text: ui.t(view.schemas[modelData][0]); chosen: section===modelData; flat: true
                    onClicked: ui.cmd(modelData)
                }
            }
        }
        Panel {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 190
            ColumnLayout {
                anchors.fill: parent; anchors.margins: view.height<700?10:18; spacing: 9
                RowLayout {
                    Layout.fillWidth: true
                    Caption {
                        Layout.fillWidth: true; font.bold: true; font.pixelSize: 17
                        objectName: "recordCount"
                        text: ui.t((view.schemas[section]||[""])[0])+"    "+(s.loadingRecords?"…":
                              !s.continuous?s.records.length+(s.moreRecords?"+":""):
                              s.recordQuery?ui.t("Найдено {found} из {total}").replace("{found}",ui.num(s.recordMatched)).replace("{total}",ui.num(s.recordTotal)):ui.num(s.recordTotal))
                    }
                    Btn {
                        objectName: "openTermTransfer"; visible: section==="glossary"
                        symbol: "exchange"; text: ui.t("Обмен терминами")
                        enabled: !s.busy && !s.termEditing; Layout.preferredWidth: 198
                        Layout.preferredHeight: 34; onClicked: transfer.open()
                    }
                    Btn { visible: !s.continuous; flat: true; text: "‹   "+ui.t("Назад"); enabled: !s.loadingRecords && s.recordPage>0
                          Layout.preferredWidth: 85; Layout.preferredHeight: 28; onClicked: view.run(s.recordPage-1) }
                    Caption { visible: !s.continuous; text: String(s.recordPage+1); color: ui.blue }
                    Btn { visible: !s.continuous; flat: true; text: ui.t("Далее")+"   ›"; enabled: !s.loadingRecords && s.moreRecords
                          Layout.preferredWidth: 85; Layout.preferredHeight: 28; onClicked: view.run(s.recordPage+1) }
                }
                ClearableSearch {
                    id: search; objectName: "recordSearch"; clearName: "clearRecordSearch"; skin: ui
                    Layout.fillWidth: true; Layout.preferredHeight: 38; maximumLength: 512
                    placeholderText: ui.t(section==="search"?"Ключ, оригинал или перевод":"Поиск")
                    onTextEdited: delay.restart()
                    onAccepted: { delay.stop(); view.run(0) }
                }
                Rectangle {
                    Layout.fillWidth: true; Layout.preferredHeight: 36; color: ui.ghost; radius: 7
                    TableRow { anchors.fill: parent; heading: true }
                }
                ListView {
                    id: list; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    objectName: "recordList"
                    enabled: !s.loadingRecords
                    model: s.continuous?bridge.reportList:s.records; boundsBehavior: Flickable.StopAtBounds
                    onCountChanged: if (count && currentIndex<0 && s.continuous) currentIndex=0
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: entry
                        required property int index
                        required property var modelData
                        width: ListView.view.width; height: s.compact?38:54
                        color: list.currentIndex===index?ui.active:pointer.containsMouse?ui.ghost:ui.panel
                        TableRow { anchors.fill: parent; record: entry.modelData }
                        Rectangle { width: parent.width; height: 1; color: ui.borderColor; anchors.bottom: parent.bottom }
                        MouseArea {
                            id: pointer; anchors.fill: parent; hoverEnabled: true
                            onClicked: mouse => {
                                let i=entry.index
                                if (section==="undo" && mouse.x<entry.width/view.fields.length) bridge.undoSet("toggle",i)
                                list.currentIndex=i; list.forceActiveFocus()
                            }
                            onDoubleClicked: {
                                if(section==="glossary" && entry.modelData.id) edit.start(entry.modelData)
                                else if (view.hasLink) bridge.openRecord(entry.index)
                            }
                        }
                    }
                    Keys.onReturnPressed: if (view.hasLink) bridge.openRecord(currentIndex)
                    Caption {
                        visible: !list.count; anchors.centerIn: parent; color: ui.muted
                        text: ui.t(s.loadingRecords?"Загрузка…":section==="search"&&!search.text?"Введите запрос":"Нет записей")
                    }
                }
            }
        }
        Panel {
            id: edit
            objectName: "termEditor"
            visible: section==="glossary" && s.termEditing
            Layout.fillWidth: true; Layout.preferredHeight: 172
            property var original: ({})
            property var modes: ["preferred","required","forbidden"]
            property bool confirm: false
            function start(row) {
                if (!s.termEditing) ui.cmd("editGlossary")
                original=row; confirm=false
                src.text=row.source_term||""; dst.text=row.target_term||""
                mode.currentIndex=Math.max(0,modes.indexOf(row.mode))
                src.forceActiveFocus()
            }
            function submit(action) {
                bridge.termAction(action,original,src.text,dst.text,modes[mode.currentIndex])
                confirm=false
            }
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 10
                enabled: !s.busy
                Caption { font.bold: true; font.pixelSize: 17; text: ui.t(edit.original.id?"Изменить термин":"Новый термин") }
                RowLayout {
                    FormField { id: src; skin: ui; Layout.fillWidth: true; placeholderText: ui.t("Термин") }
                    FormField { id: dst; skin: ui; Layout.fillWidth: true; placeholderText: ui.t("Перевод") }
                    Choice {
                        id: mode; skin: ui; Layout.preferredWidth: 200
                        model: [ui.t("Предпочтительный"),ui.t("Обязательный"),ui.t("Не переводить")]
                    }
                }
                Row {
                    spacing: 10
                    Btn { primary: true; text: ui.t("Сохранить"); enabled: !!src.text.trim()
                          onClicked: edit.submit(edit.original.id?"edit":"add") }
                    Btn { text: ui.t("Отмена"); onClicked: view.run(s.recordPage) }
                    Btn { visible: !!edit.original.id; text: ui.t(edit.confirm?"Подтвердить удаление":"Удалить")
                          onClicked: if(edit.confirm) edit.submit("delete"); else edit.confirm=true }
                }
            }
        }
        Panel {
            visible: !edit.visible
            Layout.fillWidth: true; Layout.preferredHeight: Math.min(335,view.height*0.33)
            ColumnLayout {
                anchors.fill: parent; anchors.margins: view.height<700?10:18; spacing: 8
                Caption { Layout.fillWidth: true; font.pixelSize: 17; font.bold: true
                    text: section==="undo"?ui.t("Поздние правки сохранятся. Файлы игры не изменятся."):section==="search"?ui.t("Приоритет не определён"):ui.t("Подробности") }
                ScrollView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    TextArea {
                        textFormat: TextEdit.PlainText; readOnly: true; selectByMouse: true
                        text: !list.count?"—":view.fields.map(k=>ui.t(view.labels[k])+"         "+view.cell(view.current,k)).join("\n")
                        wrapMode: TextEdit.Wrap; font.family: "Segoe UI"; font.pixelSize: 14
                        color: ui.ink; background: null; onTextChanged: cursorPosition=0
                    }
                }
                Caption {
                    visible: view.confirmDiscard; color: ui.amber; Layout.fillWidth: true
                    text: ui.t("Удалить все неприменённые черновики задания? Потраченный лимит не вернётся.")
                }
                Row {
                    spacing: 10
                    Btn {
                        objectName: "applyUndo"
                        visible: section==="undo"; primary: true
                        enabled: s.undoSelected>0 && !s.busy && !s.loadingRecords
                        text: ui.t("Вернуть строки")+" ("+s.undoSelected+")"; onClicked: ui.cmd("applyUndo")
                    }
                    Btn { visible: section==="undo"; text: ui.t("Выбрать все"); onClicked: bridge.undoSet("all",0) }
                    Btn { visible: section==="undo"; text: ui.t("Снять выбор"); onClicked: bridge.undoSet("none",0) }
                    Btn { visible: section==="undo"; text: ui.t("Изменить выбор"); enabled: list.count>0 && !view.current.blocked
                          onClicked: { let i=list.currentIndex; bridge.undoSet("toggle",i); list.currentIndex=i } }
                    Btn { visible: section==="links"; enabled: list.count>0 && !s.busy; primary: true
                          text: ui.t("Выбрать перевод"); onClicked: bridge.linkProvider(list.currentIndex) }
                    Btn { visible: section==="links"; enabled: !s.busy && !s.loadingRecords
                          text: ui.t("Не учитывать"); onClicked: bridge.linkProvider(-1) }
                    Btn {
                        visible: section==="drafts" && s.game==="ck3"; enabled: !s.busy && !s.loadingRecords
                        text: ui.t("Проверить / продолжить"); onClicked: ui.cmd("reviewSaved")
                    }
                    Btn {
                        visible: section==="drafts"; enabled: !s.busy && !s.loadingRecords && list.count>0
                        text: ui.t(view.confirmDiscard?"Подтвердить удаление":"Отменить задание")
                        onClicked: {
                            if (view.confirmDiscard) ui.cmd("discardDrafts")
                            view.confirmDiscard=!view.confirmDiscard
                        }
                    }
                    Btn { visible: section==="derived"; enabled: !!view.current.source
                          text: ui.t("Добавить термин"); onClicked: edit.start({source_term:view.current.source,target_term:view.current.target}) }
                    Btn { visible: section==="glossary"; enabled: !!view.current.id
                          text: ui.t("Изменить термин"); onClicked: edit.start(view.current) }
                    Btn { visible: section==="glossary" && s.game==="ck3"; enabled: !s.busy; width: 220
                          text: ui.t("Обновить из локальной базы")
                          onClicked: bridge.termAction("community",{},"","","") }
                    Btn { visible: section==="glossary" && s.game==="ck3"; width: 119
                          text: "Workshop"; onClicked: ui.cmd("communityPage") }
                    Btn {
                        visible: section==="jobs" || section==="actions"; enabled: list.count>0
                        text: ui.t(section==="jobs"?"Результаты задания":"Показать изменения")
                        onClicked: bridge.recordDetails(list.currentIndex)
                    }
                    Btn {
                        objectName: "undoRecord"; visible: section==="changes"; enabled: list.count>0
                        text: ui.t(view.current.kind==="remove_service" ? "Вернуть строки" : "Отменить применение"); onClicked: ui.cmd("undoRecord")
                    }
                    Btn {
                        objectName: "historyRemovalFiles"
                        visible: section==="changes" && view.current.kind==="remove_service"
                        enabled: list.count>0 && !s.busy && !s.loadingRecords
                        text: ui.t(view.current.undone ? "Возврат файлов" : "Изменения файлов")
                        onClicked: tasks.reviewRemovalFiles(list.currentIndex)
                    }
                    Btn { text: ui.t("Проверить переводы"); visible: section==="inbox"; primary: true
                          enabled: list.count>0; onClicked: bridge.openRecord(list.currentIndex) }
                    Btn { text: ui.t(section==="playsets"?"Выбрать плейсет":"Открыть мод"); visible: view.hasLink
                          primary: true; enabled: list.count>0; onClicked: bridge.openRecord(list.currentIndex) }
                    Btn { text: ui.t("Сверить изменения"); visible: section==="storage"; onClicked: bridge.refresh() }
                    Btn { text: ui.t("Назад"); visible: section!=="undo"; onClicked: ui.cmd(section==="drafts"?"jobs":section==="changes"?"actions":"home") }
                }
            }
        }
    }
}
