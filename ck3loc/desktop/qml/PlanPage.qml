import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: view
    required property var ui
    property var s: ui.s
    property bool bulk: s.system==="bulk"
    property bool inlinePage: bulk
    property var plan: s.plan||({})
    property bool details: false
    readonly property bool localOnly: s.planProvider==="glossary"
    property var groups: ["remaining","missing","stale","placeholder","errors","all","selected"]
    property var captions: ["Без перевода и устаревшие","Только недостающие","Только устаревшие","Заглушки","С ошибками","Все строки","Выбранные строки"]
    property var first: (plan.projects||[])[0]||({})
    property bool ready: !!plan.plan_id && !s.planning
    onVisibleChanged: details=false
    function update(scope, provider, batch) {
        details=false
        bridge.replan(scope,provider,batch)
    }
    function inspect() {
        details=true
        bridge.inspectPlan(0)
    }
    component Txt: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
        textFormat: Text.PlainText
    }
    component Btn: ControlButton { ui: view.ui; Layout.preferredHeight: 38; Layout.preferredWidth: 170 }
    component Panel: Rectangle { radius: 11; color: view.ui.panel; border.color: view.ui.borderColor }
    component Select: Choice { skin: view.ui;
        id: field
        background: Panel { radius: 7; border.color: field.activeFocus?view.ui.accent:view.ui.borderColor }
        contentItem: Txt { leftPadding: 8; rightPadding: 22; text: field.currentText }
        Layout.fillWidth: true; Layout.preferredHeight: 36
    }
    component LabelValue: RowLayout {
        required property string label
        required property string value
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.maximumHeight: 43
        Txt { Layout.preferredWidth: 187; text: ui.t(parent.label); color: ui.muted }
        Txt { Layout.fillWidth: true; text: parent.value }
    }
    component KeyTable: ListView {
        Layout.fillWidth: true; Layout.fillHeight: true; clip: true
        ScrollBar.vertical: ScrollBar {}
        model: s.planRows
        delegate: Column {
            required property var modelData
            width: ListView.view.width-14; spacing: 5; bottomPadding: 10
            Txt { width: parent.width; text: modelData.name+"    "+modelData.id+"   /   "+modelData.key; color: ui.blue; font.bold: true; wrapMode: Text.Wrap }
            Txt { width: parent.width; text: modelData.text; wrapMode: Text.Wrap }
            Txt { width: parent.width; text: modelData.target||"—"; wrapMode: Text.Wrap; color: ui.muted }
            Txt { visible: !!modelData.proposed; width: parent.width; text: (modelData.donor_name||modelData.donor||"")+"  →  "+(modelData.proposed||""); color: ui.green; wrapMode: Text.Wrap }
            Txt { width: parent.width; text: modelData.file+"    "+modelData.line+"    /    "+modelData.category+"    /    "+modelData.route; color: ui.muted; wrapMode: Text.Wrap }
            Rectangle { width: parent.width; height: 1; color: ui.borderColor }
        }
    }

    Rectangle { anchors.fill: parent; color: inlinePage?ui.base:"#550e1523"; MouseArea { anchors.fill: parent; onClicked: ui.cmd("home") } }
    SinglePlan {
        ui: view.ui; controller: view
        visible: view.visible && !view.bulk && !view.details
        anchors.centerIn: parent
    }
    Panel {
        objectName: bulk?"bulkPlan":"planRows"
        visible: bulk || details
        anchors.centerIn: parent
        width: inlinePage?parent.width-36:Math.min(616,parent.width-22)
        height: inlinePage?parent.height-36:Math.min(748,parent.height-16)
        color: inlinePage?ui.base:ui.panel; border.width: inlinePage?0:1
        MouseArea { anchors.fill: parent }
        ColumnLayout {
            anchors.fill: parent; anchors.margins: bulk?3:height<610?12:22
            spacing: height<610?5:12
            Flickable {
                id: viewport; objectName: "planViewport"
                Layout.fillWidth:true; Layout.fillHeight:true
                contentWidth:width; contentHeight:form.height; clip:true
                boundsBehavior:Flickable.StopAtBounds
                flickableDirection:Flickable.VerticalFlick
                ScrollBar.vertical: ScrollBar {}
                Connections {
                    target:view
                    function onDetailsChanged() { viewport.contentY=0 }
                }
                ColumnLayout {
                    id: form
                    width: viewport.width-(bulk && !details?14:0)
                    height: bulk && !details?Math.max(viewport.height,implicitHeight):viewport.height
                    spacing: viewport.height<610?5:12
                    RowLayout {
                        Layout.fillWidth: true
                        Column {
                            Layout.fillWidth: true; spacing: 4
                            Txt { text: ui.t(bulk?"Перевод нескольких модов":s.advanced?"Расширенный перевод":"Быстрый перевод"); font.pixelSize: inlinePage?23:19; font.bold: true }
                            Txt { width: parent.width; text: (bulk?s.gameName:s.name+"     "+s.active)+"    "+s.source+"  →  "+s.target; color: ui.muted; font.pixelSize: 12 }
                        }
                        Btn { text: "×"; size: 20; flat: true; Layout.preferredHeight: 32; Layout.preferredWidth: 32; onClicked: ui.cmd("home") }
                    }
                    Rectangle { Layout.fillWidth: true; height: 1; color: ui.borderColor }
                    RowLayout {
                        visible: bulk && !details
                        Btn { text: ui.t("Выбор модов"); chosen: true; flat: true; onClicked: ui.cmd("home") }
                        Btn { text: ui.t("Черновики"); flat: true; onClicked: ui.cmd("jobs") }
                        Btn { objectName: "bulkGlossary"; enabled: s.planProvider!=="glossary"
                            chosen: !enabled || (s.planOptions||{}).use_glossary!==false
                            symbol: chosen?"book":""; text: ui.t("Глоссарий"); onClicked: bridge.toggleGlossary() }
                    }
                    RowLayout {
                        visible: !details
                        Txt { Layout.fillWidth: true; text: ui.t("Какие строки переводить"); color: ui.muted; font.pixelSize: 12 }
                        ReplaceService { objectName: "bulkReplaceService"; ui: view.ui; plan: view.plan }
                        IncludePlaceholders { objectName: "bulkPlaceholders"; ui: view.ui }
                    }
                    Select {
                        visible: !details
                        model: view.captions.slice(0,s.planScope==="selected"?7:6).map(v=>ui.t(v))
                        currentIndex: view.groups.indexOf(s.planScope)
                        onActivated: view.update(view.groups[currentIndex],s.planProvider,s.planBatch)
                    }
                    Panel {
                        visible: bulk && !details
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 156
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 16
                            Txt { text: ui.t("Состав перевода")+"    "+(plan.projects||[]).length; font.pixelSize: 17; font.bold: true }
                            component GridLine: Row {
                                property var values
                                property bool heading: false
                                property var donors: ({})
                                Repeater {
                                    model: parent.values
                                    Txt {
                                        required property int index
                                        required property var modelData
                                        height: parent.height; width: parent.width*(index===0?0.28:index===7?0.15:index===6?0.12:0.09)
                                        text: String(modelData); color: parent.heading?ui.muted:index===0?ui.blue:ui.ink
                                        font.pixelSize: parent.heading?12:14
                                        fontSizeMode: parent.heading?Text.HorizontalFit:Text.FixedSize
                                        minimumPixelSize: 10
                                        HoverHandler { id: donorHover; enabled: index===5 && !parent.parent.heading }
                                        HoverHint {
                                            skin: view.ui
                                            hovered: donorHover.hovered && label.length>0
                                            label: Object.values(parent.parent.donors||{}).sort((a,b)=>b.count-a.count)
                                                .map(d=>d.name+"    "+ui.num(d.count)).join("\n")
                                        }
                                    }
                                }
                            }
                            GridLine {
                                Layout.fillWidth: true; Layout.preferredHeight: 36; heading: true
                                values: ["Мод","Осталось","Устарело","Ошибки","В плане","Глоссарий",view.localOnly?"Без перевода":"К отправке","Назначение"].map(v=>ui.t(v))
                            }
                            ListView {
                                objectName: "bulkProjectRows"
                                Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                                // Put actionable projects first without changing the order used for export.
                                model: (plan.projects||[]).slice().sort((a,b)=>
                                    Number(!!(b.outboundCount+b.reuseCount))-Number(!!(a.outboundCount+a.reuseCount)))
                                ScrollBar.vertical: ScrollBar {}
                                delegate: GridLine {
                                    required property var modelData
                                    property var p: modelData
                                    donors: p.donors||({})
                                    height: 48; width: ListView.view.width
                                    values: [p.name+"    "+p.id,p.summary.remaining,p.summary.stale,p.summary.errors,
                                             p.outboundCount+p.reuseCount,p.glossary,view.localOnly?p.after_glossary:p.outboundCount,ui.t(p.write==="patch_mod"?"Отдельный патч":"В мод")]
                                }
                            }
                        }
                    }
                    RowLayout {
                        visible: !details
                        Layout.fillWidth: true; spacing: 12
                        Repeater {
                            model: view.localOnly?["glossary","after_glossary","outbound"]:["total","glossary","reused","outbound"]
                            Rectangle {
                                required property string modelData
                                required property int index
                                Layout.fillWidth: true; Layout.preferredWidth: 100; Layout.preferredHeight: view.height<750?56:78
                                color: ui.ghost; radius: 9
                                Column {
                                    x: 13; anchors.verticalCenter: parent.verticalCenter; spacing: 3
                                    Txt { text: view.localOnly?ui.t(["Глоссарий","Без перевода","К отправке"][index]):
                                                index===2?ui.t("Память")+" + "+ui.t("Игра"):ui.t(["Выбрано","Глоссарий","","К отправке"][index]); color: ui.muted; font.pixelSize: 12 }
                                    Txt { text: ui.num(modelData==='reused'?(plan.reused||0)-(plan.glossary||0):plan[modelData]); color: [ui.ink,ui.blue,ui.green,ui.ink][index]; font.pixelSize: 22; font.bold: true }
                                }
                            }
                        }
                    }
                    RowLayout {
                        visible: !details; Layout.fillWidth: true
                        Txt { Layout.preferredWidth: 187; text: ui.t("Способ перевода"); color: ui.muted }
                        Select {
                            model: s.providers.map(k=>ui.providerTitle(k)); currentIndex: s.providers.indexOf(s.planProvider)
                            onActivated: view.update(s.planScope,s.providers[currentIndex],s.planBatch)
                        }
                    }
                    RowLayout {
                        visible: !details; enabled: s.planProvider!=="glossary"; Layout.fillWidth: true
                        opacity: enabled?1:0.5
                        Txt { Layout.preferredWidth: 187; text: ui.t("Строк на запрос"); color: ui.muted }
                        SpinBox {
                            objectName: "bulkBatch"
                            from: 1; to: s.batchLimit||1000; editable: true; enabled: to>1
                            value: Math.min(s.planBatch||40,to)
                            onValueModified: view.update(s.planScope,s.planProvider,value)
                        }
                        Txt { Layout.fillWidth: true; text: ui.t("Лимит")+"   "+ui.num(plan.batch)+"    "+ui.t("Запросы")+"   "+ui.num(plan.requests) }
                        AdaptiveSettings { ui: view.ui; Layout.preferredWidth: 190; Layout.preferredHeight: 38 }
                        Btn { visible: (s.planProvider||"").endsWith("_free"); enabled: visible; opacity: enabled?1:0; chosen: !!(s.planOptions||{}).web_pack
                            text: ui.t(chosen?"По одной строке":"Объединять до 8 строк"); onClicked: bridge.toggleWebPack() }
                    }
                    LabelValue { visible: !bulk && !details; label: "Модель"; value: plan.model||"—" }
                    LabelValue { visible: !bulk && !details; label: "Куда сохранить"; value: !ready?"—":ui.t(first.write==="patch_mod"?"Отдельный патч":"В мод") }
                    LabelValue {
                        visible: !details; label: "Объём исходника"
                        value: ui.localeCode==="ru" ?
                            ui.num(plan.characters)+" "+ui.ruForm(plan.characters,"символ","символа","символов")+"    "+
                            ui.num(plan.bytes)+" "+ui.ruForm(plan.bytes,"байт","байта","байт") :
                            ui.num(plan.characters)+"   "+ui.t("символов")+"    "+ui.num(plan.bytes)+"   "+ui.t("байт")
                    }
                    LabelValue {
                        visible: !details; label: "Экспорт для LLM"
                        value: ui.localeCode==="ru" ?
                            ui.num(plan.parts)+" "+ui.ruForm(plan.parts,"часть по","части по","частей по")+" "+
                            ui.num(plan.part_size)+" "+ui.ruForm(plan.part_size,"ключу","ключа","ключей") :
                            ui.num(plan.parts)+"    "+ui.num(plan.part_size)+" "+ui.t("ключей в части")
                    }
                    RowLayout {
                        visible: details
                        Btn { text: ui.t("Назад"); onClicked: details=false }
                        Item { Layout.fillWidth: true }
                        Btn { text: "‹"; Layout.preferredWidth: 40; enabled: ready && s.planPage>0; onClicked: bridge.inspectPlan(s.planPage-1) }
                        Txt { text: String(s.planPage+1) }
                        Btn { text: "›"; Layout.preferredWidth: 40; enabled: ready && (s.planPage+1)*50<plan.total; onClicked: bridge.inspectPlan(s.planPage+1) }
                    }
                    KeyTable { visible: details }
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: explanation.implicitHeight+22; color: ui.ghost; radius: 9
                        Txt {
                            id: explanation; width: parent.width-28; anchors.centerIn: parent; wrapMode: Text.Wrap
                            text: s.planning?ui.t("Пересчёт плана…"):s.planError||ui.t(s.planProvider==="glossary"?"Только точные совпадения. Без сети и оплаты. Проверьте строки перед применением.":"Результат попадёт в черновик. Учтена память без непроверенных сервисных строк. Ваниль отключена. Стоимость неизвестна.")
                            color: s.planError?ui.red:ui.muted; font.pixelSize: 13
                        }
                    }
                }
            }
            RowLayout {
                visible: !details; Layout.fillWidth: true
                Btn { text: ui.t("Показать строки и файлы"); enabled: ready && plan.total>0; Layout.preferredWidth: 205; onClicked: view.inspect() }
                Btn { visible: bulk && s.game==="ck3"; text: ui.t("Импорт результатов…"); onClicked: ui.cmd("importMany") }
                Item { Layout.fillWidth: true }
                Btn {
                    primary: true; Layout.preferredWidth: 210
                    text: ui.t(s.game==="ck3"?"Настроить и проверить":"Закрыть")
                    enabled: s.game!=="ck3" || (ready && plan.total>0)
                    onClicked: s.game==="ck3"?bridge.inspectPlan(-1):ui.cmd("home")
                }
            }
        }
    }
}
