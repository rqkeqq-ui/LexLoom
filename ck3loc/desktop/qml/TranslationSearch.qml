import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Rectangle {
    id: view
    required property var ui
    property int tab: 0
    property bool manual: false
    property string query: ""
    property string managing: ""
    property var candidates: (ui.s.records||[]).map((r,i)=>Object.assign({row:i},r)).filter(r=>
        (manual || r.suggested || !!query) && (!query || (r.mod_name+" "+r.mod_id).toLowerCase().includes(query))
        && (dependencies.currentIndex!==2 || r.dependency)
        && (compatibility.currentIndex<1 || r.compatibility===["","same","different","unknown"][compatibility.currentIndex])
        && (modified.currentIndex<1 || (r.modified && Date.now()-Date.parse(r.modified)<[0,30,90,365][modified.currentIndex]*86400000))
        && (source.currentIndex<1 || (source.currentIndex===1?r.source==="workshop":source.currentIndex===2?r.source==="local":r.known)))
    property int installed: candidates.filter(r=>r.installed).length
    property var current: results.currentItem ? results.currentItem.modelData : null
    property var returnTo: null
    function openCandidate(mid, targetTab) {
        returnTo={id:mid, y:results.contentY}
        bridge.comparePatch(mid,targetTab)
    }
    onVisibleChanged: if (visible && returnTo) Qt.callLater(restoreCandidate)
    function restoreCandidate() {
        if (!visible || !returnTo) return
        const index=results.model.findIndex(r=>r.mod_id===returnTo.id)
        if (index>=0) {
            results.currentIndex=index
            results.contentY=Math.max(0,Math.min(returnTo.y,results.contentHeight-results.height))
        }
        returnTo=null
    }
    function search() {
        let q=input.text.trim().toLowerCase()
        let m=q.match(/[?&]id=(\d+)/)
        query=m?m[1]:q
    }
    color: "#550e1523"
    MouseArea { anchors.fill: parent }
    component Caption: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Btn: ControlButton { ui: view.ui; Layout.preferredHeight: 37; Layout.preferredWidth: 150 }
    component Rule: Rectangle { Layout.fillWidth: true; color: view.ui.borderColor; implicitHeight: 1 }
    Rectangle {
        objectName: "translationSearch"; anchors.centerIn: parent
        width: Math.min(view.width-24,890); height: Math.min(view.height-20,tab===0?796:654)
        radius: 16; color: ui.panel; border.color: ui.borderColor
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 22; spacing: 13
            RowLayout {
                Rectangle { implicitWidth: 40; implicitHeight: 40; radius: 11; color: ui.active
                    Impl.IconImage { color: ui.blue; anchors.centerIn: parent; source: ui.ico("link"); width: 18; height: 18 } }
                ColumnLayout {
                    Layout.fillWidth: true
                    Caption { text: ui.t("Поиск русификатора"); font.pixelSize: 20; font.bold: true }
                    Caption { Layout.fillWidth: true; text: (ui.s.lookupName||ui.s.name)+"    "+(ui.s.lookupId||ui.s.active)+"    "+ui.languageTitle(ui.s.source)+"  →  "+ui.languageTitle(ui.s.target); color: ui.muted }
                }
                Btn { text: "×"; flat: true; size: 20; Layout.preferredWidth: 36; onClicked: ui.cmd("home") }
            }
            Rule {}
            RowLayout {
                spacing: 13
                ColumnLayout {
                    Layout.fillWidth: true
                    Caption { text: ui.t("Название, ID или ссылка Workshop"); color: ui.muted; font.pixelSize: 13 }
                    ClearableSearch { id: input; objectName: "workshopQuery"; clearName: "clearWorkshop"; Layout.fillWidth: true; skin: ui; placeholderText: ui.s.name
                        onAccepted: view.search(); onTextEdited: view.search() }
                }
                ColumnLayout {
                    Caption { text: ui.t("Источник")+"    "+ui.languageTitle(ui.s.target); color: ui.muted; font.pixelSize: 13 }
                    Choice { id: source; Layout.preferredWidth: 208; skin: ui
                        model: [ui.t("Все источники"),"Workshop",ui.t("Локальные моды")].concat(
                                   ui.communityAvailable ? ["Community Database"] : []) }
                }
                Btn { objectName: "workshopSearch"; Layout.alignment: Qt.AlignBottom
                    text: ui.t(ui.s.steamSearching?"Поиск…":"Искать в Steam"); primary: true
                    enabled: !!ui.s.appId && !ui.s.loadingRecords && !ui.s.steamSearching && !ui.s.busy
                    onClicked: {
                        view.managing=""
                        view.tab=0
                        view.search()
                        if (/^\d+$/.test(view.query)) input.text=view.query
                        bridge.searchWorkshop(input.text,dependencies.currentIndex!==1)
                    }
                }
            }
            RowLayout {
                Caption { text: ui.t("Версия"); color: ui.muted }
                Choice { id: compatibility; objectName: "patchCompatibility"; Layout.preferredWidth: 148; skin: ui
                    model: [ui.t("Любая"),ui.t("Совпадает"),ui.t("Отличается"),ui.t("Неизвестна")] }
                Item { Layout.fillWidth: true }
                Caption { text: ui.t("Зависимости"); color: ui.muted }
                Choice { id: dependencies; objectName: "patchDependencies"; Layout.preferredWidth: 192; skin: ui
                    model: [ui.t("Проверить в Steam"),ui.t("Только по названию"),ui.t("Требуется оригинал")] }
                Item { Layout.fillWidth: true }
                Caption { text: ui.t("Дата"); color: ui.muted }
                Choice { id: modified; objectName: "patchDate"; Layout.preferredWidth: 150; skin: ui
                    model: [ui.t("Любая дата"),ui.t("За 30 дней"),ui.t("За 90 дней"),ui.t("За год")] }
            }
            RowLayout {
                Repeater {
                    model: [ui.t("Все"),ui.t("Установленные"),ui.t("Не установлены")]
                    Btn { required property int index; required property string modelData
                        chosen: view.tab===index; flat: true; Layout.preferredWidth: index===0?100:170
                        text: modelData+" ("+[view.candidates.length,view.installed,view.candidates.length-view.installed][index]+")"
                        onClicked: view.tab=index }
                }
                Item { Layout.fillWidth: true }
                Btn { flat: true; text: ui.t("Обновить список"); symbol: "refresh"; enabled: !ui.s.loadingRecords
                      onClicked: bridge.listRecords("links","",0) }
            }
            Caption { text: ui.t(manual?"Выбор связи вручную":"Переводы сообщества"); font.pixelSize: 17; font.bold: true }
            ListView {
                id: results; clip: true; Layout.fillWidth: true; Layout.fillHeight: true; spacing: 12
                model: view.candidates.filter(r=>!view.tab || r.installed===(view.tab===1))
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    id: row
                    required property var modelData
                    required property int index
                    width: results.width-8; height: 151; radius: 11; color: ui.panel
                    border.color: modelData.own?"#b68b35":results.currentIndex===index?ui.accent:ui.borderColor
                    MouseArea { anchors.fill: parent; onClicked: results.currentIndex=row.index }
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 15; spacing: 7
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: row.modelData.mod_name; font.pixelSize: 16; font.weight: Font.DemiBold; color: ui.blue }
                            Caption { visible: !!row.modelData.own || !!row.modelData.recommended
                                text: ui.t(row.modelData.own?"Моя публикация":"Рекомендуется"); color: row.modelData.own?ui.amber:ui.green }
                            Caption { text: row.modelData.linked?ui.t("Связан"):""; color: ui.blue }
                            Caption { text: ui.t(row.modelData.installed?"Установлен":"Не установлен"); color: row.modelData.installed?ui.green:ui.muted }
                        }
                        Caption {
                            Layout.fillWidth: true; text: [row.modelData.mod_id,row.modelData.supported,row.modelData.modified?ui.formatDate(row.modelData.modified):"",row.modelData.reason].filter(Boolean).join("    "); color: ui.muted; font.pixelSize: 13
                            HoverHandler { id: reasonHover }
                            HoverHint { skin: view.ui; hovered: reasonHover.hovered; label: row.modelData.reason||"" }
                        }
                        Caption { Layout.fillWidth: true; text: row.modelData.installed?
                            ui.t("Строк в патче")+" "+ui.num(row.modelData.patch)+"    "+ui.patchCoverage(row.modelData.usable,row.modelData.eligible)+"    "+
                            ui.num(row.modelData.covered)+" "+ui.t("общих ключей из")+" "+ui.num(row.modelData.total)+"    "+ui.t("Добавится переводов")+" "+ui.num(row.modelData.additional):
                            ui.t("Покрытие станет известно после установки и проверки ключей.") }
                        RowLayout {
                            Btn { objectName:"searchCard_"+row.modelData.mod_id; visible: row.modelData.installed; text: ui.t("Открыть карточку"); onClicked: view.openCandidate(row.modelData.mod_id,0) }
                            Btn { visible: row.modelData.installed; text: ui.t("Сравнить"); onClicked: view.openCandidate(row.modelData.mod_id,1) }
                            WorkshopLink { id:page; ui:view.ui; Layout.preferredHeight:37; Layout.preferredWidth:row.modelData.installed?128:228
                                  itemId:row.modelData.mod_id; objectName:"searchWorkshop_"+itemId }
                            WorkshopButton { ui:view.ui; Layout.preferredHeight:37; Layout.preferredWidth:134
                                  itemId:row.modelData.mod_id; installed:!!row.modelData.installed; visible:page.visible && !row.modelData.conflict }
                            Item { Layout.fillWidth: true }
                            Btn { objectName: "manageLink"; visible: row.modelData.installed; chosen: view.managing===row.modelData.mod_id
                                  text: ui.t("Управлять связью"); onClicked: {
                                      results.currentIndex=row.index
                                      view.managing=view.managing===row.modelData.mod_id?"":row.modelData.mod_id
                                  } }
                        }
                    }
                }
                Caption { visible: !results.count; anchors.centerIn: parent; color: ui.muted
                    text: ui.t(ui.s.loadingRecords?"Проверяем совпадения…":"Нет совпадений. Проверьте фильтр или выберите связь вручную.") }
            }
            Rule {}
            RowLayout {
                Caption { Layout.fillWidth: true; text: ui.s.steamStatus||ui.t("Поиск отправит в Steam название мода."); color: ui.muted; font.pixelSize: 12 }

            }
            Rectangle {
                id: actions; objectName: "linkActions"; visible: !!view.current && view.managing===view.current.mod_id
                Layout.fillWidth: true; Layout.preferredHeight: 60; radius: 9; color: ui.ghost
                RowLayout {
                    anchors.fill: parent; anchors.margins: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Caption { Layout.fillWidth: true; text: view.current?view.current.mod_name:""; font.weight: Font.DemiBold }
                        Caption { Layout.fillWidth: true; color: ui.muted; font.pixelSize: 12
                            text: ui.t(view.current && !view.current.covered?"Общих ключей нет. Покрытие не изменится.":"Связь меняет покрытие и план. Файлы останутся без изменений.") }
                    }
                    Btn { objectName: "ignoreLink"; text: ui.t("Не учитывать"); onClicked: bridge.linkProvider(-1) }
                    Btn { text: ui.t("Закрепить перевод"); primary: true; enabled: !!view.current && view.current.covered>0
                          onClicked: bridge.linkProvider(view.current.row) }
                }
            }
            RowLayout {
                Btn { text: ui.t("Связать вручную"); chosen: view.manual; onClicked: { view.manual=!view.manual; view.tab=0 } }
                Item { Layout.fillWidth: true }
                Btn { objectName: "automaticLink"; text: ui.t("Автоподбор"); enabled: !ui.s.loadingRecords; onClicked: bridge.linkProvider(-2) }
                Btn { visible: !actions.visible; text: ui.t("Не учитывать"); enabled: !ui.s.loadingRecords; onClicked: bridge.linkProvider(-1) }
                Btn { objectName: "chooseLink"; visible: !actions.visible; text: ui.t("Выбрать перевод"); primary: true; enabled: !!view.current && view.current.installed && view.current.covered>0 && !ui.s.loadingRecords
                      onClicked: bridge.linkProvider(view.current.row) }
            }
        }
    }
}
