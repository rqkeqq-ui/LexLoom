import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: view
    required property var ui
    objectName: "patchTabs"
    color: ui.base
    property var p: ui.s.patch
    property int tab: p.tab||0
    property var groups: ["all","common","missing","extra"]
    readonly property bool shortPage: height<760
    property bool restored: false
    Component.onCompleted: {
        if (p.entry) {
            query.text=p.entry.query
            filter.currentIndex=groups.indexOf(p.entry.group)
        }
    }
    onPChanged: if (p.entry && p.id && !restored) {
        restored=true
        Qt.callLater(restorePosition)
    }
    function restorePosition() {
        if (!p.entry || !rows.count) return
        rows.currentIndex=Math.min(rows.count-1,Math.max(0,p.entry.index))
        rows.contentY=Math.max(0,Math.min(p.entry.scroll,rows.contentHeight-rows.height))
    }
    function run(i) { bridge.patchRows(groups[Math.max(0,filter.currentIndex)],query.text,i) }
    function showGroup(index) {
        delay.stop()
        query.clear()
        filter.currentIndex=index
        view.tab=1
        view.run(0)
    }
    function position(info) { return info.position?info.position+"    "+ui.t(info.enabled?"Включён":"Выключен"):ui.t("Нет данных") }
    component Caption: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Heading: Caption { font.pixelSize: 18; font.bold: true }
    component Panel: Rectangle { radius: 12; color: view.ui.panel; border.color: view.ui.borderColor }
    component Btn: ControlButton { ui: view.ui; Layout.preferredHeight: 36; Layout.preferredWidth: 160 }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: view.shortPage?10:16; spacing: view.shortPage?8:15
        RowLayout {
            Btn { objectName:"patchBack"; text: "‹   "+ui.t(p.fromHub||p.fromSearch?"Назад":p.direct?"Библиотека":"К оригиналу"); onClicked: ui.cmd("home") }
            Item { Layout.fillWidth: true }
            Repeater {
                model: ["Обзор","Строки патча","Порядок загрузки"]
                Btn { required property int index; required property string modelData
                    text: ui.t(modelData); chosen: view.tab===index; flat: true; onClicked: view.tab=index }
            }
            Item { Layout.fillWidth: true }
            Caption { text: ui.t("Только чтение"); color: ui.muted }
            Btn { objectName: "patchRefresh"; text: ui.t("Обновить"); symbol: "refresh"; Layout.preferredWidth: 120
                  enabled: !!p.id && !ui.s.busy && !ui.s.loadingRecords; onClicked: bridge.refresh() }
        }
        Panel {
            visible: view.tab===0; Layout.fillWidth: true; Layout.preferredHeight: view.shortPage?190:243
            RowLayout {
                anchors.fill: parent; spacing: 18
                Rectangle {
                    Layout.preferredWidth: Math.min(432,view.width*0.32); Layout.fillHeight: true; color: ui.ghost; radius: 12
                    Image { anchors.fill: parent; source: p.cover||""; mipmap: true; fillMode: Image.PreserveAspectFit; cache: false }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.rightMargin: 22; spacing: view.shortPage?6:11
                    Heading { Layout.fillWidth: true; text: ui.t(ui.s.target==="russian"?"Русификатор":"Перевод")+"    /    "+(p.name||"…")+"    "+(p.id||"") }
                    Caption { text: ui.t("Автор")+"   "+(p.author||"—")+"    "+ui.t("Версия")+"   "+(p.version||"—") }
                    Caption { text: ui.languageTitle(ui.s.target)+"    "+ui.t("Файлы")+"   "+ui.num(p.files) }
                    Caption {
                        objectName: "patchCoverageCard"; Layout.fillWidth: true; color: ui.blue
                        text: ui.t("Строк в патче")+"   "+ui.num(p.total)+"        "+
                              (p.eligible?ui.t("Покрытие оригинала")+"   ":"")+ui.patchCoverage(p.usable,p.eligible,p.originals)
                        HoverHandler { id: coverageHover }
                        HoverHint { skin: view.ui; hovered: coverageHover.hovered; label: ui.patchBreakdown(p.originals)||parent.text }
                    }
                    Caption { Layout.fillWidth: true; text: p.description||ui.t("Нет описания"); color: ui.muted
                        maximumLineCount: view.shortPage?1:3; wrapMode: Text.Wrap
                        HoverHandler { id:descriptionHover }
                        HoverHint { skin:view.ui; hovered:descriptionHover.hovered; label:p.description||"" } }
                    Row {
                        spacing:8
                        WorkshopLink { id:patchLink; ui:view.ui; itemId:p.id||""; objectName:"patchWorkshop_"+itemId
                            width:view.width>965?228:122; height:36 }
                        WorkshopButton { installed:true; ui:view.ui; itemId:p.id||""; visible:patchLink.visible
                            width:134; height:36 }
                        Btn { objectName: "patchVisibility"; enabled: !!p.id; width:198; height:36
                            text: ui.t(p.hidden?"Вернуть в библиотеку":"Скрыть из библиотеки")
                            onClicked: bridge.togglePatchVisibility() }
                    }
                }
            }
        }
        Panel {
            Layout.fillWidth: true; Layout.preferredHeight: 74
            RowLayout {
                anchors.fill: parent; anchors.margins: 16
                Heading { Layout.fillWidth: true; text: p.originalId?[p.originalName,p.originalId].filter(Boolean).join("    "):
                    ui.t(p.originals && p.originals.length>1?"Несколько оригиналов":"Оригинал не определён"); color: ui.blue }
                Btn { objectName: "patchCommon"; text: ui.t("Общих ключей")+"   "+ui.num(p.common); onClicked: view.showGroup(1) }
                Btn { text: ui.t("Нет в патче")+"   "+ui.num(p.missing); onClicked: view.showGroup(2) }
                Btn { text: ui.t("Лишние")+"   "+ui.num(p.extra); onClicked: view.showGroup(3) }
                Btn { objectName:"patchOriginal"; enabled: !!p.originalId && !ui.s.loadingRecords
                      text: ui.t(p.direct?"Открыть оригинал":"Изменить связь")
                      onClicked: p.direct?bridge.openOriginal(view.tab,rows.currentIndex,rows.contentY,query.text,view.groups[filter.currentIndex]):ui.cmd("lookup") }
            }
        }
        Panel {
            Layout.fillWidth: true; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: view.shortPage?12:20; spacing: view.shortPage?7:14
                Heading { text: ui.t(["Сопоставление строк","Определения ключей","Порядок загрузки"][view.tab]) }
                RowLayout {
                    visible: view.tab!==2
                    ClearableSearch { id: query; objectName: "patchSearch"; clearName: "clearPatchSearch"
                        skin: ui; Layout.fillWidth: true; placeholderText: ui.t("Поиск по тексту")
                        onAccepted: { delay.stop(); view.run(0) }
                        onTextEdited: delay.restart()
                        Timer { id: delay; interval: 180; onTriggered: view.run(0) } }
                    Choice { id: filter; objectName:"patchFilter"; skin: ui; Layout.preferredWidth: 174
                        model: [ui.t("Все ключи"),ui.t("Совпадения"),ui.t("Нет в патче"),ui.t("Лишние")]; onActivated: view.run(0) }
                    Btn { text: "‹"; Layout.preferredWidth: 40; enabled: p.page>0; onClicked: view.run(p.page-1) }
                    Caption { text: String((p.page||0)+1)+" / "+Math.max(1,Math.ceil((p.count||0)/50)) }
                    Btn { text: "›"; Layout.preferredWidth: 40; enabled: (p.page+1)*50<p.count; onClicked: view.run(p.page+1) }
                }
                Row {
                    Layout.fillWidth: true
                    Repeater {
                        model: view.tab===2?["Плейсет","Оригинал","Патч"]:["Ключ","Оригинал","Русификатор","Файл и строка"]
                        Caption { required property string modelData; width: parent.width/(view.tab===2?3:4); color: ui.muted; text: ui.t(modelData) }
                    }
                }
                ListView {
                    id: rows; objectName:"patchRows"; clip: true; Layout.fillWidth: true; Layout.fillHeight: true
                    model: view.tab===2?p.orders:p.rows
                    ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: entry
                        required property var modelData
                        required property int index
                        width: rows.width; height: 45; color: rows.currentIndex===index?ui.active:ui.panel
                        property var fields: modelData.patch?[modelData.name,view.position(modelData.original),view.position(modelData.patch)]:
                            [modelData.key,modelData.original,modelData.translation,modelData.file+"    "+modelData.line]
                        Row {
                            anchors.fill: parent
                            Repeater {
                                model: entry.fields
                                Caption { required property var modelData; width: entry.width/entry.fields.length; height: entry.height
                                    rightPadding: 8; leftPadding: 6; text: modelData||"—" }
                            }
                        }
                        MouseArea { anchors.fill: parent; onClicked: rows.currentIndex=entry.index }
                    }
                    Caption { visible: !rows.count; anchors.centerIn: parent; color: ui.muted; text: ui.t(ui.s.loadingRecords?"Загрузка…":"Нет данных") }
                }
                ScrollView {
                    visible: view.tab===1; Layout.fillWidth: true; Layout.preferredHeight: 100; clip: true
                    TextArea { readOnly: true; selectByMouse: true; textFormat: TextEdit.PlainText; color: ui.ink; wrapMode: TextEdit.Wrap
                               text: rows.currentItem?rows.currentItem.fields.join("\n"):""; background: null }
                }
                Caption { Layout.fillWidth: true; color: ui.muted; text: ui.t("Порядок плейсета не изменяется. Без данных лаунчера приоритет неизвестен.") }
            }
        }
    }
}
