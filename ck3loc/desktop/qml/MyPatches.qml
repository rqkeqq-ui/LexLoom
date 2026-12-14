import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: view
    required property var ui
    readonly property var rows: ui.s.myPublications||[]
    readonly property int selectedRow: Math.max(0,rows.findIndex(r=>r.item===selectedId))
    readonly property var current: rows[selectedRow]||({})
    readonly property bool linked: !!current.id
    readonly property string section: linked || ui.s.authorTab==="statistics" ? ui.s.authorTab||"overview" : "overview"
    readonly property var review: ui.s.authorReview||({})
    readonly property bool reviewing: !!review.item && review.item===current.item
    property string originalId: ""
    onSelectedIdChanged: { originalId=""; detachId="" }
    readonly property bool metrics: section==="statistics"
    readonly property var pageData: ui.s.authorPage||({})
    function show(section, page) {
        bridge.authorSection(current.id||"",section,page||0)
        scroll.contentItem.contentY=0
    }
    property string detachId: ""
    property string selectedId: ""
    onRowsChanged: {
        if (!rows.length) { selectedId=""; return }
        if(!rows.some(r=>r.item===selectedId)) selectedId=rows[0].item
        Qt.callLater(alignSelection)
    }
    spacing: 14
    function alignSelection() {
        if (rows.length && list.currentIndex!==selectedRow) list.currentIndex=selectedRow
    }
    function metric(key) {
        const delta=current[key+"Delta"]
        if(delta===undefined || delta===null) return ui.num(current[key])
        const day=ui.formatDate((current[key+"Since"]||"").slice(0,10))
        return ui.num(current[key])+"    "+(delta>0?"+":"")+delta+"    "+day
    }
    component Label: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; elide: Text.ElideRight
    }
    component Tab: ControlButton {
        ui:view.ui; Layout.fillWidth:true; Layout.preferredWidth:1; Layout.preferredHeight:34
        flat:true; enabled:!view.ui.s.busy
    }
    component Field: Item {
        width:parent.width; height:Math.max(caption.implicitHeight,number.implicitHeight)
        required property string label
        required property string value
        Label { id:caption; width:Math.max(0,parent.width-number.width-8); text:view.ui.t(parent.label); color:view.ui.muted }
        Label { id:number; anchors.right:parent.right; width:Math.min(implicitWidth,parent.width*0.68); text:parent.value; font.weight:Font.DemiBold }
    }
    component Panel: Rectangle { radius:12; color:view.ui.panel; border.color:view.ui.borderColor }
    component CopyLink: ControlButton {
        required property string link
        ui:view.ui; width:parent.width; height:36; visible:!!link
        onClicked:{ clip.text=link; clip.selectAll(); clip.copy(); clip.deselect() }
        TextEdit { id:clip; visible:false; textFormat:TextEdit.PlainText }
    }
    Label { objectName:"ownerAccess"; Layout.fillWidth:true; wrapMode:Text.Wrap; color:ui.muted
        visible:!current.ownerConfirmed; text:ui.t("Авторство через SteamCMD пока не подтверждено. Публичная проверка не отличает скрытую работу от удалённой.") }
    Label { Layout.fillWidth:true; wrapMode:Text.Wrap; color:ui.muted
        text:ui.s.hubNotice||ui.t("Синхронизация загружает ваши публикации через текущий или сохранённый сеанс Steam Community. Без входа доступны данные связанных модов.") }
    RowLayout {
        Layout.fillHeight:true; Layout.fillWidth:true; Layout.minimumHeight:180; spacing:16
        Panel {
            Layout.fillHeight:true; Layout.fillWidth:true
            ListView {
                id:list; anchors.fill:parent; anchors.margins:12; clip:true; spacing:6
                model: view.rows.length
                delegate: ControlButton {
                    readonly property var modelData: view.rows[index]||({})
                    required property int index
                    ui:view.ui; enabled:!view.ui.s.busy; width:list.width-10; height:76; flat:true; chosen:view.selectedRow===index
                    onClicked:{ view.detachId=""; view.selectedId=modelData.item; list.currentIndex=index; view.show('overview') }
                    contentItem:RowLayout {
                        spacing:12
                        Image { visible:!!modelData.cover; Layout.preferredHeight:58; Layout.preferredWidth:58; mipmap:true; source:modelData.cover||"" }
                        ColumnLayout {
                            Layout.fillWidth:true
                            Label { Layout.fillWidth:true; text:modelData.title||""; font.weight:Font.DemiBold; color:modelData.ownerConfirmed?ui.blue:ui.ink }
                            Label { Layout.fillWidth:true; text:modelData.id ? view.ui.formatDate(modelData.updated)+"     "+view.ui.coverage(modelData.translated,modelData.eligible)+"     "+view.ui.num(modelData.translated)+" / "+view.ui.num(modelData.eligible) : ui.t("Нет связи")+"    "+(modelData.missingOriginal?ui.t("Не установлен"):""); color:view.ui.muted }
                        }
                        ColumnLayout {
                            visible:list.width>490; Layout.preferredWidth:148
                            Label { Layout.fillWidth:true; text:ui.t("Подписчики")+"   "+ui.num(modelData.subscriptions); color:ui.muted }
                            Label { Layout.fillWidth:true; text:modelData.stale?ui.t("Устарело"):ui.t(["Для всех","Только друзья","Только я","По ссылке"][modelData.visibility]||"Нет данных")
                                color:modelData.stale?ui.amber:ui.muted }
                        }
                        WorkshopLink { ui:view.ui; objectName:"myItem_"+itemId; itemId:modelData.item||""
                            Layout.preferredWidth:36; Layout.preferredHeight:36; flat:true }
                    }
                }
                Label { visible:!parent.count; anchors.centerIn:parent; color:ui.muted
                    text:ui.t(ui.s.mineLoading?"Загрузка…":"Связанных публикаций пока нет") }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        Panel {
            objectName:"authorCard"; visible:!!current.item; Layout.preferredWidth:Math.min(520,view.width*0.5); Layout.fillHeight:true
            ScrollView {
                id:scroll; anchors.fill:parent; anchors.margins:20; clip:true; contentWidth:availableWidth
                Column {
                    width:scroll.availableWidth-10; spacing:14
                    Item {
                        width:parent.width; height:Math.max(36,heading.implicitHeight)
                        Label { id:heading; width:Math.max(0,parent.width-130); anchors.verticalCenter:parent.verticalCenter
                            text:current.title||""; font.pixelSize:18; font.bold:true; wrapMode:Text.Wrap }
                        WorkshopLink { ui:view.ui; itemId:current.item||""; objectName:"myCard_"+itemId
                            width:122; height:36; anchors.right:parent.right; anchors.verticalCenter:parent.verticalCenter }
                    }
                    Label { width:parent.width; color:ui.amber; visible:!!current.stale; text:ui.t("Оригинал обновлён позже перевода") }
                    GridLayout {
                        width:parent.width; columns:width<385?2:3; rowSpacing:4; columnSpacing:4
                        Tab { objectName:"authorOverview"; chosen:view.section==="overview"; text:ui.t("Обзор"); onClicked:view.show("overview") }
                        Tab { objectName:"author_lines"; visible:view.linked; chosen:view.section==="lines"; text:ui.t("Строки"); onClicked:view.show("lines") }
                        Tab { objectName:"author_changes"; visible:view.linked; chosen:view.section==="changes"; text:ui.t("Изменения"); onClicked:view.show("changes") }
                        Tab { objectName:"authorPublish"; visible:view.linked; chosen:view.section==="publication"; text:ui.t("Публикация"); onClicked:view.show("publication") }
                        Tab { objectName:"authorStatistics"; chosen:view.metrics; text:ui.t("Статистика"); onClicked:view.show("statistics") }
                        Tab { objectName:"author_history"; visible:view.linked; chosen:view.section==="history"; text:ui.t("История"); onClicked:view.show("history") }
                    }
                    Image { objectName:"authorArt"; width:parent.width; height:Math.min(168,parent.width/2); fillMode:Image.PreserveAspectFit; mipmap:true
                        visible:!!current.cover && section==='overview'; source:current.cover||"" }
                    Label {
                        visible:view.section==="publication" && !ui.s.publication.pages
                        width:parent.width; wrapMode:Text.Wrap
                        text:pageData.error || ui.t("Загрузка…")
                    }
                    Loader {
                        width:parent.width
                        visible:active
                        active:view.section==="publication" && ui.s.authorKey===current.id && !!ui.s.publication.pages
                        sourceComponent:InlinePublication { ui:view.ui }
                    }
                    Column {
                        width:parent.width; spacing:8
                        visible:["lines","changes","history"].includes(view.section)
                        Label { width:parent.width; text:pageData.error || (pageData.rows?ui.num(pageData.total):ui.t("Загрузка…")); color:ui.muted }
                        Repeater {
                            model:pageData.rows||[]
                            Column {
                                required property var modelData
                                spacing:3; width:parent.width
                                Label { width:parent.width; text:modelData.key||modelData.kind||""; color:ui.blue }
                                Label { width:parent.width; text:modelData.before||modelData.created_at||""; wrapMode:Text.Wrap; color:ui.muted }
                                Label { width:parent.width; text:modelData.after||""; wrapMode:Text.Wrap }
                                Rectangle { width:parent.width; height:1; color:ui.borderColor }
                            }
                        }
                        RowLayout {
                            width:parent.width
                            Tab { text:ui.t("Назад"); enabled:pageData.page>0; onClicked:view.show(view.section,pageData.page-1) }
                            Tab { text:ui.t("Далее"); enabled:!!pageData.more; onClicked:view.show(view.section,pageData.page+1) }
                        }
                    }
                    Column {
                    visible:view.section==="overview" || view.metrics
                    width:parent.width; spacing:12
                    Label { width:parent.width; text:view.linked ? ui.t("Оригинал")+"    "+(current.name||"") : ui.t("Нет связи")+(current.missingOriginal?"    "+current.missingOriginal+"    "+ui.t("Не установлен"):""); color:ui.muted; wrapMode:Text.Wrap }
                    Column {
                        width:parent.width; spacing:8
                        visible:!view.linked && !view.metrics && !!current.ownerConfirmed && !current.ambiguous
                        Choice {
                            id:original; objectName:"authorOriginal"; width:parent.width; skin:view.ui
                            visible:!view.reviewing && !current.missingOriginal
                            model:visible && current.item ? [{id:"",name:ui.t("Выберите оригинал")}].concat(bridge.authorOriginals(current.item)) : []
                            textRole:"name"; valueRole:"id"; currentIndex:Math.max(0,indexOfValue(view.originalId))
                            onActivated:index=>view.originalId=valueAt(index)
                        }
                        ControlButton {
                            objectName:"reviewAuthorLink"; ui:view.ui; width:parent.width; height:36
                            visible:!view.reviewing
                            enabled:!!(current.missingOriginal||view.originalId) && !ui.s.mineLoading && !ui.s.busy
                            text:ui.t(current.missingOriginal?"Убрать локальную привязку":"Связать вручную")
                            onClicked:bridge.reviewAuthorLink(current.missingOriginal||view.originalId,current.item)
                        }
                        Column {
                            visible:view.reviewing; width:parent.width; spacing:6
                            Label { width:parent.width; wrapMode:Text.Wrap
                                text:(view.review.title||current.title||"")+"    "+(current.item||"")+"\n"+(view.review.name||"")+"    "+(view.review.id||"")+"\n"+ui.t(current.missingOriginal?"Черновик, история и публикация в Steam сохранятся.":"Связать публикацию с проектом локально. Steam и файлы игры не изменятся.") }
                            RowLayout {
                                width:parent.width
                                Tab { objectName:"cancelAuthorLink"; text:ui.t("Отмена"); onClicked:bridge.decideAuthorLink(view.review.id,current.item,false) }
                                Tab { objectName:"confirmAuthorLink"; text:ui.t(current.missingOriginal?"Убрать привязку":"Связать вручную")
                                    onClicked:bridge.decideAuthorLink(view.review.id,current.item,true) }
                            }
                        }
                    }
                    Label { width:parent.width; visible:!view.metrics && !!current.description
                        text:current.description||""; wrapMode:Text.Wrap; maximumLineCount:5 }
                    Field { visible:!!current.creator; label:"SteamID"; value:current.creator||"" }
                    Field { visible:!!current.checkedAt; label:"Проверка"; value:ui.formatDate((current.checkedAt||"").slice(0,10))+"   "+(current.checkedAt||"").slice(11,16) }
                    Field { label:"Workshop ID"; value:current.item||"" }
                    Field { visible:!view.metrics; label:"Первая публикация"; value:ui.formatDate(current.created) }
                    Field { visible:!view.metrics; label:"Публикация обновлена"; value:ui.formatDate(current.updated) }
                    Field { visible:!view.metrics && view.linked; label:"Мод обновлён"; value:ui.formatDate(current.original) }
                    Field { objectName:"authorVisibility"; label:"Видимость"; value:ui.t(["Для всех","Только друзья","Только я","По ссылке"][current.visibility]||"—") }
                    Rectangle { width:parent.width; height:1; color:ui.borderColor }
                    Field { objectName:"authorMetrics"; visible:view.metrics; label:"Просмотры"; value:view.metric("views") }
                    Field { objectName:"authorVisitors"; visible:view.metrics && current.uniqueVisitors!=null; label:"Уникальные посетители"; value:view.metric("uniqueVisitors") }
                    Field { objectName:"authorSubscriptions"; visible:view.metrics; label:"Подписчики"; value:view.metric("subscriptions") }
                    Field { visible:view.metrics && current.lifetimeSubscriptions!=null; label:"Подписки за всё время"; value:view.metric("lifetimeSubscriptions") }
                    Field { objectName:"authorFavorites"; visible:view.metrics; label:"В избранном"; value:view.metric("favorites") }
                    Label { width:parent.width; wrapMode:Text.Wrap; color:ui.muted; visible:!current.verified && !current.ownerConfirmed
                        text:ui.s.mineLoading?ui.t("Проверка…"):current.verification==="unknown"?ui.t("Не удалось проверить. Публикация может быть закрыта.") : ui.t("Локальные данные. Закрытые предметы могут быть недоступны для статистики.") }
                    ControlButton { ui:view.ui; objectName:"editMyPublication"; visible:view.linked; primary:true; width:parent.width; height:40
                        text:ui.t("Изменить публикацию и видимость"); onClicked:view.show("publication") }

                    ControlButton { ui:view.ui; visible:view.linked; width:parent.width; height:36; enabled:!ui.s.mineLoading && !ui.s.busy
                        text:ui.t("Убрать локальную привязку"); onClicked:view.detachId=current.item }
                    Column {
                        visible:!!view.detachId && view.detachId===current.item; width:parent.width; spacing:6
                        Label { width:parent.width; wrapMode:Text.Wrap; text:current.title+"  "+view.detachId+"\n"+ui.t("Черновик, история и публикация в Steam сохранятся.") }
                        RowLayout {
                            width:parent.width
                            Tab { text:ui.t("Отмена"); onClicked:view.detachId="" }
                            Tab { text:ui.t("Убрать привязку"); enabled:!ui.s.mineLoading && !ui.s.busy
                                onClicked:{bridge.forgetPublication(current.id,view.detachId); view.detachId=""} }
                        }
                    }
                    Column {
                    visible:view.linked; width:parent.width; spacing:12
                    Rectangle { width:parent.width; height:1; color:ui.borderColor }
                    Label { text:ui.t("Необходимые предметы Workshop"); font.weight:Font.DemiBold }
                    Label { width:parent.width; wrapMode:Text.Wrap; color:ui.muted
                        text:ui.t("Добавьте предметы на странице публикации в Steam. Глоссарий нужен переводчикам. Не включайте его в плейсет.") }
                    ControlButton { ui:view.ui; width:parent.width; height:38
                        text:ui.t("Изменить необходимые предметы"); onClicked:bridge.workshopAction([current.item],"requirements") }
                    CopyLink { objectName:"originalLink"; text:ui.t("Скопировать ссылку на оригинал"); link:current.originalUrl||"" }
                    CopyLink { objectName:"glossaryLink"; text:ui.t("Скопировать ссылку на глоссарий"); link:current.glossaryUrl||"" }
                    }
                    }
                }
            }
        }
    }
}
