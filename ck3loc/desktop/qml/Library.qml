import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: lib
    required property var ui
    property var s: ui.s
    property bool byKey: false
    property bool typing: searchBox.activeFocus
    property var headers: ["Мод","ID","Переведено","Всего строк","Осталось","Состояние","Переведён (дата)","Обновлён","Источники",""]
    property var fields: ["name","id","done","total","left","group","updated","changed","sources",""]
    // Keep dates, numeric IDs and header actions legible at 980 px, including playset order.
    // The title, coverage and source columns take most of the extra room on wide screens.
    readonly property var minimums: [142,83,117,68,95,96,86,83,78,36]
    readonly property var widths: [302,96,268,88,106,117,120,99,204,46]
    property var hidden: []
    readonly property int positionWidth: s.playset?(width<1100?40:56):0
    readonly property var columnWidths: {
        const available = width-positionWidth
        const total = a => a.reduce((sum,w,i)=>sum+(hidden.includes(i)?0:w),0)
        const minimum = total(minimums), preferred = total(widths)
        const factor = Math.max(0, (available-minimum)/(preferred-minimum))
        return widths.map((w,i) => hidden.includes(i) ? 0 :
                          minimums[i]+(w-minimums[i])*factor)
    }
    readonly property int inset: width-positionWidth<1200?5:10
    function col(i) { return columnWidths[i] }
    function focusSearch() { searchBox.forceActiveFocus(); searchBox.selectAll() }
    function reset() { byKey=false; searchBox.clear(); bridge.search("",false); sourceFilter("") }
    function sourceFilter(k) { bridge.installation(k) }
    component Btn: ControlButton { ui: lib.ui; height: 31; size: 12 }
    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 13; color: ui.ink; textFormat: Text.PlainText
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    Rectangle {
        width: parent.width; height: 40; color: ui.strip
        Row {
            anchors.fill: parent; anchors.margins: 5; spacing: 5
            Rectangle {
                width: parent.width-459-splitButton.width-glossaryButton.width-10-(clearSelection.visible?clearSelection.width+5:0); height: 31; radius: 7; color: ui.panel; border.color: searchBox.activeFocus?ui.accent:ui.borderColor
                Row {
                    x: 4; y: 3
                    Btn { flat: true; width: 54; height: 25; text: ui.t("Мод"); chosen: !byKey; onClicked: { byKey=false; bridge.search(searchBox.text,false) } }
                    Btn { flat: true; width: 59; height: 25; text: ui.t("Ключ"); chosen: byKey; onClicked: { byKey=true; bridge.search(searchBox.text,true) } }
                }
                TextField {
                    id: searchBox; objectName: "librarySearch"; x: 124; width: parent.width-180; height: 31; font.family: "Segoe UI"; font.pixelSize: 13
                    color: ui.ink; placeholderTextColor: ui.muted; background: null
                    placeholderText: ui.t(byKey?"Поиск по ключу":"Название мода или ID")
                    onAccepted: { delay.stop(); bridge.search(text,byKey); if (byKey) ui.cmd("search") }
                    onTextEdited: delay.restart()
                    Timer { id: delay; interval: 90; onTriggered: bridge.search(searchBox.text,byKey) }
                }
                Txt { visible: !searchBox.length; x: parent.width-45; height: parent.height; text: "Ctrl F"; font.pixelSize: 10; color: ui.muted }
                Btn { objectName: "libraryClear"; visible: searchBox.length>0; x: parent.width-36; width: 32; flat: true; text: "×"; size: 20
                      onClicked: { delay.stop(); searchBox.clear(); bridge.search("",byKey); searchBox.forceActiveFocus() } }
            }
            Btn { objectName:"clearSelection"; id: clearSelection; visible: ui.progress.selected>0
                width:lib.width>1160?182:74; text:(width>100?ui.t("Снять выделение"):"×")+"  "+ui.progress.selected
                onClicked:bridge.selectMod("",0)
                Accessible.name:ui.t("Снять выделение")
                HoverHint { skin:ui; hovered:clearSelection.hovered; label:ui.t("Снять выделение")+"  Esc" } }
            Btn {
                id: glossaryButton; objectName: "libraryGlossary"
                width: lib.width>1100?150:38; symbol: "book"
                text: width>50?ui.t("По глоссарию"):""
                Accessible.name: ui.t("По глоссарию")
                onClicked: ui.cmd("glossaryBatch")
                HoverHint { skin: ui; hovered: glossaryButton.hovered; label: ui.t("По глоссарию")+"    "+ui.t("Предпросмотр перевода") }
            }
            Btn { objectName:"librarySort"; width: 143; text: ui.t("Сортировка модов"); symbol: "sort"; onClicked: sortMenu.toggleMenu()
                SurfaceMenu { skin: ui; id: sortMenu; y: parent.height
                    SurfaceAction { skin: ui; visible: !!s.playset; text: ui.t("Порядок плейсета"); onTriggered: bridge.sort("position") }
                    Repeater { model: 9
                        SurfaceAction { skin: ui; required property int index; text: ui.t(lib.headers[index]); checked: ui.progress.order===lib.fields[index]
                            onTriggered: bridge.sort(lib.fields[index]) }
                    }
                }
            }
            Btn { objectName: "libraryFilters"; width: 94; text: ui.t("Фильтр"); symbol: "filter"; onClicked: filters.visible=!filters.visible
                chosen: Object.keys(s.filters||{}).length>0
                LibraryFilters { id: filters; ui: lib.ui; y: parent.height+4; x: parent.width-width }
            }
            Btn { width: 94; text: ui.t("Компактно"); symbol: "compact"; chosen: s.compact; onClicked: ui.cmd("compact") }
            Btn { id: splitButton; objectName: "splitPatches"; width: lib.width>1130?151:38; symbol: "link"; chosen: s.splitPatches
                text: width>50?ui.t("Разделить список"):""; onClicked: ui.cmd("splitPatches")
                HoverHint { skin: ui; hovered: splitButton.hovered; label: ui.t("Показать моды и переводы отдельными группами") } }
            Btn { objectName:"libraryColumns"; width: 108; text: ui.t("Столбцы"); symbol: "columns"; onClicked: columns.toggleMenu()
                SurfaceMenu { skin: ui; id: columns; y: parent.height
                    SurfaceAction { skin: ui; text: ui.t("Стандартные"); onTriggered: lib.hidden=[] }
                    Repeater { model: 8
                        SurfaceAction { skin: ui; required property int index; text: ui.t(lib.headers[index+1]); checked: !lib.hidden.includes(index+1)
                            onTriggered: lib.hidden=checked?lib.hidden.concat([index+1]):lib.hidden.filter(x=>x!==index+1) }
                    }
                }
            }
        }
    }
    readonly property var audit: s.audit || ({})
    readonly property int auditHeight: s.game==="ck3" ? 39 : 0
    readonly property string auditLabel: (s.auditError ? ui.t("Ошибка проверки") :
        audit.date ? ui.t(audit.stale?"Старый журнал CK3":"Журнал CK3")+"  "+audit.date+"      "+ui.t("Ключи")+"  "+ui.num(audit.logged) : ui.t("Нет журнала CK3")) +
        (audit.check?"      "+ui.t("Проверить")+"  "+ui.num(audit.attention):"") +
        (s.suspectCount?"      "+ui.t("Возможно на английском")+"  "+ui.num(s.suspectCount):"")
    Rectangle {
        objectName: "auditBanner"
        y: 40; height: lib.auditHeight; width: parent.width; visible: height>0
        color: ui.panel
        Rectangle { x: 10; y: 15; width: 8; height: 8; radius: 4; color: ui.amber }
        Txt { x: 26; height: parent.height; width: parent.width-175; text: lib.auditLabel; font.pixelSize: 12 }
        Btn { objectName:"auditOpen"; anchors.right: parent.right; anchors.rightMargin: 6; y: 4; width: 134
              text: ui.t("Подробнее"); onClicked: auditPopup.open() }
    }
    Popup {
        id: auditPopup; objectName: "auditPopup"; parent: Overlay.overlay
        anchors.centerIn: parent; width: Math.min(880,parent.width-40); height: Math.min(650,parent.height-42)
        modal: true; focus: true; padding: 18
        background: Rectangle { radius: 10; color: ui.panel; border.color: ui.borderColor }
        property int page: 0
        property int revision: s.auditRevision || 0
        property var results: ({total:0,rows:[]})
        property var kinds: ["","collision","missing","blank","log","found","english","emptySource"]
        property var labels: ["Все","Конфликт ключей","Нет в файлах","Пустая строка","Журнал CK3","Есть в файлах","Возможно на английском","Пустой оригинал"]
        function reload(reset) {
            if (!visible) return
            if (reset) page=0
            results=bridge.auditPage(kinds[scopeBox.currentIndex] || "", auditQuery.text, page)
            auditList.positionViewAtBeginning()
        }
        onOpened: { reload(true); if (s.repair.session_id) repairPopup.open() }
        onRevisionChanged: reload(true)
        ColumnLayout {
            anchors.fill: parent; spacing: 9
            RowLayout {
                Layout.fillWidth: true
                Txt { text: ui.t("Проверить запуск CK3"); font.pixelSize: 19; font.weight: Font.DemiBold; Layout.fillWidth:true }
                Btn { objectName:"repairPreview"; implicitWidth:165; primary:true
                    enabled:!s.repairBusy && !s.busy && !s.auditRunning
                    text:ui.t(s.repairBusy?"Подготовка…":"Исправить всё")
                    onClicked:bridge.command("repairPreview") }
                Btn { objectName: "auditScan"; text: ui.t(s.auditRunning?"Проверка…":"Сверить файлы"); enabled: !s.auditRunning
                    implicitWidth: 165; onClicked: bridge.command("gameAudit") }
                Btn { text: "×"; implicitWidth: 34; size: 20; Accessible.name:ui.t("Закрыть"); onClicked: auditPopup.close() }
            }
            Txt { visible:!!s.repairMessage; Layout.fillWidth:true; text:s.repairMessage; wrapMode:Text.WordWrap; color:ui.amber }
            Txt { Layout.fillWidth:true; text:lib.auditLabel; color:ui.amber }
            Txt { Layout.fillWidth:true; wrapMode: Text.WordWrap; font.pixelSize:12; color:ui.muted
                text: s.auditError || ui.t("Процент относится к индексу. Состав модов и файлы могли измениться после записи журнала. Английские фразы требуют проверки.") }
            Txt { visible:!!lib.audit.check; Layout.fillWidth:true; color:ui.muted; font.pixelSize:12; wrapMode:Text.WordWrap
                text: ui.t("Моды")+"  "+lib.audit.enabled+"      "+ui.t("Недоступно")+"  "+(lib.audit.unavailable+lib.audit.unreadable_files)+"      "+ui.t("Конфликт ключей")+"  "+lib.audit.logged_collisions+"      "+ui.t("Нет перевода")+"  "+lib.audit.absent_count+"      "+ui.t("Пустой оригинал")+"  "+lib.audit.empty_source_count }
            RowLayout {
                Layout.fillWidth:true
                TextField { id:auditQuery; objectName:"auditQuery"; Layout.fillWidth:true; Layout.preferredHeight:34
                    placeholderText:ui.t("Поиск по ключу"); color:ui.ink; selectByMouse:true
                    background: Rectangle { radius:6; color:ui.base; border.color:ui.borderColor }
                    onTextChanged: auditDelay.restart()
                    Timer { id:auditDelay; interval:150; onTriggered:auditPopup.reload(true) }
                }
                ComboBox { id:scopeBox; Layout.preferredWidth:220; Layout.preferredHeight:34
                    model:auditPopup.labels.map(label=>ui.t(label)); onActivated:auditPopup.reload(true) }
            }
            ListView {
                id:auditList; objectName:"auditList"; Layout.fillWidth:true; Layout.fillHeight:true
                clip:true; model:auditPopup.results.rows
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: auditList.width-12; height: 58; color: index%2?ui.panel:ui.strip
                    Txt { x:8; y:6; height:21; width:parent.width-230; text:modelData.key; font.weight:Font.DemiBold
                        HoverHint { skin:ui; hovered: keyHover.hovered; label:parent.text }
                        HoverHandler {id:keyHover} }
                    Txt { x:8; y:29; height:20; width:parent.width-142; font.pixelSize:12; color:ui.muted; text:modelData.note||""
                        HoverHint { skin:ui; hovered:noteHover.hovered && !!modelData.note; label:modelData.note||"" }
                        HoverHandler {id:noteHover} }
                    Txt { anchors.right:parent.right; anchors.rightMargin:8; y:6; height:19; font.pixelSize:12
                        color:modelData.kind==="found"?ui.blue:ui.amber
                        text:ui.t(auditPopup.labels[auditPopup.kinds.indexOf(modelData.kind)]) }
                    Btn { anchors.right:parent.right; anchors.rightMargin:5; y:27; width:126; height:26; flat:true
                        text:ui.t(modelData.mid?"Открыть":"Поиск по ключу")
                        onClicked:{
                            auditPopup.close()
                            delay.stop()
                            lib.byKey=true
                            searchBox.text=modelData.key
                            bridge.search(modelData.key,true)
                            if(modelData.mid) { bridge.openMod(modelData.mid); bridge.selectLine(modelData.key) }
                        } }
                }
                Txt { anchors.centerIn:parent; visible:!auditList.count; text:ui.t("Нет совпадений"); color:ui.muted }
            }
            RowLayout {
                Layout.fillWidth:true
                Txt { Layout.fillWidth:true; text:ui.t("Всего")+"  "+ui.num(auditPopup.results.total) }
                Btn { text:"‹"; size:20; implicitWidth:42; enabled:auditPopup.page>0
                    onClicked:{auditPopup.page--;auditPopup.reload(false)} }
                Txt { text:(auditPopup.page+1)+" / "+Math.max(1,Math.ceil(auditPopup.results.total/80)) }
                Btn { text:"›"; size:20; implicitWidth:42; enabled:(auditPopup.page+1)*80<auditPopup.results.total
                    onClicked:{auditPopup.page++;auditPopup.reload(false)} }
            }
        }
    }
    Popup {
        id: repairPopup; objectName:"repairPopup"; parent: Overlay.overlay
        anchors.centerIn: parent; width: Math.min(850,parent.width-56); height: Math.min(610,parent.height-70)
        modal:true; focus:true; padding:18; closePolicy:Popup.NoAutoClose
        background:Rectangle { radius:10; color:ui.panel; border.color:ui.borderColor }
        property var plan: s.repair || ({})
        property int offset:0
        property var lines: []
        property string progress: ""
        Timer {
            interval:2000; running:repairPopup.visible && s.repairBusy; repeat:true
            onTriggered:repairPopup.progress=bridge.repairProgress()
        }
        function loadRows() {
            lines=bridge.repairPage(offset)
            repairList.positionViewAtBeginning()
        }
        onPlanChanged: {
            if (plan.session_id && auditPopup.visible && !visible) open()
            if (!plan.session_id) close()
        }
        onOpened: {offset=0; progress=""; loadRows()}
        ColumnLayout {
            anchors.fill:parent; spacing:9
            Txt { text:ui.t("Исправить всё")+"  •  CK3"; font.pixelSize:19; font.weight:Font.DemiBold }
            Txt { Layout.fillWidth:true; text:"Codex CLI (ChatGPT)  •  "+(repairPopup.plan.model||"")+"      "+ui.t("Модель")+" "+(repairPopup.plan.outbound||0)+"      "+ui.t("Локальные")+" "+(repairPopup.plan.local||0)+"      "+ui.t("Пакеты")+" "+(repairPopup.plan.initial_batches||0) }
            Txt { Layout.fillWidth:true; wrapMode:Text.WordWrap; color:ui.amber
                text:ui.t("Будут записаны активные переводы модов последнего запуска. Конфликты ключей и строки без исходника требуют ручной проверки.") }
            ListView {
                Layout.fillWidth:true; Layout.preferredHeight:75; clip:true; model:repairPopup.plan.outputs||[]
                ScrollBar.vertical: ScrollBar {}
                delegate:Txt { required property string modelData; width:parent.width-14; height:24; text:modelData; textFormat:Text.PlainText }
            }
            ListView {
                id:repairList; Layout.fillWidth:true; Layout.fillHeight:true; clip:true
                ScrollBar.vertical: ScrollBar {}
                model:repairPopup.lines
                delegate:Rectangle {
                    required property var modelData
                    width:repairList.width-14; height:56; color:ui.strip
                    Txt { x:6; width:parent.width-12; height:26; text:modelData.route+"      "+modelData.name+"      "+modelData.key }
                    Txt { x:6; y:26; height:26; width:parent.width-12; color:ui.muted; text:modelData.text; textFormat:Text.PlainText
                        HoverHint {skin:ui; hovered:repairHover.hovered; label:parent.text}
                        HoverHandler {id:repairHover} }
                }
            }
            RowLayout {
                Layout.fillWidth:true
                Btn { implicitWidth:42; text:"‹"; enabled:repairPopup.offset>0
                    onClicked:{ let base=repairPopup.offset>repairPopup.plan.outbound?repairPopup.plan.outbound:0
                        repairPopup.offset=base+Math.floor((repairPopup.offset-base-1)/50)*50;repairPopup.loadRows()} }
                Txt { text:(repairPopup.offset+1)+"–"+(repairPopup.offset+repairPopup.lines.length)+" / "+(repairPopup.plan.total||0) }
                Btn { implicitWidth:42; text:"›"; enabled:repairPopup.offset+repairPopup.lines.length<repairPopup.plan.total
                    onClicked:{repairPopup.offset+=repairPopup.lines.length;repairPopup.loadRows()} }
                Item { Layout.fillWidth:true }
                Btn { text:ui.t("Назад"); implicitWidth:108; enabled:!s.repairBusy && !s.busy; onClicked:bridge.command("repairCancel") }
                Btn { objectName:"repairApply"; implicitWidth:240; primary:true; enabled:!s.repairBusy && !s.busy
                    text:s.repairBusy ? ui.t("Выполняется")+" "+repairPopup.progress : ui.t("Применить и записать")
                    onClicked:bridge.command("repairApply") }
            }
        }
    }
    Rectangle {
        y: 40+lib.auditHeight; height: 33; width: parent.width; color: ui.dark ? ui.ghost : "#f4f4f6"
        Row {
            Btn { id: position; objectName: "positionHeader"; width: lib.positionWidth; visible: width>0; flat: true
                  text: ui.progress.order==="position"?"№ ↑":"№"; chosen: ui.progress.order==="position"
                  onClicked: bridge.sort("position")
                  HoverHint { skin: ui; hovered: position.hovered; label: ui.t("Вернуть порядок плейсета") } }
            Repeater {
                model: 10
                Item {
                    required property int index
                    width: lib.col(index); height: 33; clip: true
                    Txt { x: lib.inset; width: Math.max(0,parent.width-x-(parent.index===2?36:parent.index===4?28:3))
                        height: 33; font.pixelSize: 12; font.weight: Font.DemiBold
                        wrapMode: Text.WordWrap; maximumLineCount: 2; fontSizeMode: Text.Fit; minimumPixelSize: 11
                        color: ui.progress.order===lib.fields[index]?ui.blue:ui.muted
                        text: ui.t(lib.headers[index])+(ui.progress.order===lib.fields[index]?(ui.progress.reverse?" ↓":" ↑"):"") }
                    Rectangle { width: 1; height: parent.height; color: ui.borderColor; anchors.right: parent.right; opacity: 0.6 }
                    MouseArea { anchors.fill: parent; enabled: parent.index<9; onClicked: bridge.sort(lib.fields[parent.index]) }
                    Btn { visible: parent.index===0; flat: true; x: parent.width-70; width: 62; height: 32
                        text: ui.t("Все"); onClicked: bridge.selectMod("*",0)
                        Accessible.checked: ui.progress.selected>0 && ui.progress.selected===ui.progress.visible
                        contentItem: Row {
                            spacing: 6; leftPadding: 5
                            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 13; height: 13; radius: 3
                                color: ui.progress.selected?ui.blue:"transparent"; border.color: ui.progress.selected?ui.blue:ui.muted
                                Rectangle { visible: ui.progress.selected>0; anchors.centerIn: parent; width: 7; height: 2; color: "white"
                                    rotation: ui.progress.selected===ui.progress.visible ? -45 : 0 }
                                Rectangle { visible: ui.progress.selected>0 && ui.progress.selected===ui.progress.visible
                                    x: 2; y: 7; width: 4; height: 2; rotation: 45; color: "white" }
                            }
                            Txt { text: ui.t("Все"); color: ui.muted; height: parent.height; width: 36; font.pixelSize: 12 }
                        }
                    }
                }
            }
        }
        Btn {
            id: remainingButton; objectName:"remainingSettings"; visible:lib.col(4)>0
            x: lib.positionWidth+lib.col(0)+lib.col(1)+lib.col(2)+lib.col(3)+lib.col(4)-width
            width:28; height:32; flat:true; symbol:"filter"
            readonly property var filters:(lib.s.filters||{}).remaining||[]
            chosen:filters.length>0
            onClicked:remainingMenu.toggleMenu()
            HoverHint { skin:ui; hovered:remainingButton.hovered; label:ui.t("Осталось") }
            SurfaceMenu {
                id:remainingMenu; skin:ui; y:34; x:remainingButton.width-width; width:258
                function toggle(key) {
                    const old=remainingButton.filters
                    bridge.filterGroup("remaining",old.includes(key)?old.filter(k=>k!==key):old.concat([key]))
                }
                SurfaceAction { skin:ui; text:ui.t("Все"); checked:!remainingButton.chosen; onTriggered:bridge.filterGroup("remaining",[]) }
                SurfaceAction { skin:ui; text:ui.t("Осталось перевести"); checked:remainingButton.filters.includes("left"); onTriggered:remainingMenu.toggle("left") }
                SurfaceAction { skin:ui; text:ui.t("Завершены"); checked:remainingButton.filters.includes("complete"); onTriggered:remainingMenu.toggle("complete") }
                SurfaceAction { skin:ui; text:ui.t("Без перевода"); checked:remainingButton.filters.includes("empty"); onTriggered:remainingMenu.toggle("empty") }
                SurfaceAction { skin:ui; text:ui.t("Частично переведены"); checked:remainingButton.filters.includes("some"); onTriggered:remainingMenu.toggle("some") }
                SurfaceAction { skin:ui; text:ui.t("Только заглушки"); checked:remainingButton.filters.includes("onlyPlaceholder"); onTriggered:remainingMenu.toggle("onlyPlaceholder") }
                SurfaceAction { skin:ui; text:ui.t("Есть устаревшие"); checked:remainingButton.filters.includes("hasStale"); onTriggered:remainingMenu.toggle("hasStale") }
                MenuSeparator { }
                SurfaceAction { objectName:"hideUntranslated"; skin:ui; text:ui.t("Скрыть без перевода"); checked:remainingButton.filters.includes("skipEmpty"); onTriggered:remainingMenu.toggle("skipEmpty") }
                SurfaceAction { objectName:"hideComplete"; skin:ui; text:ui.t("Скрыть завершённые"); checked:remainingButton.filters.includes("skipDone"); onTriggered:remainingMenu.toggle("skipDone") }
            }
        }
        Btn {
            id: gear; objectName: "coverageSettings"; visible: lib.col(2)>0
            x: lib.positionWidth+lib.col(0)+lib.col(1)+lib.col(2)-36
            width: 32; height: 32; flat: true; symbol: "settings"
            onClicked: coverage.toggleMenu()
            HoverHint { skin: ui; hovered: gear.hovered; label: ui.t("Формат показателей перевода") }
            SurfaceMenu {
                id: coverage; skin: ui; y: gear.height+2; x: gear.width-width
                SurfaceAction { skin: ui; objectName: "coverage_numbers"; text: ui.t("Количество строк")
                    checked: s.coverageFormat==="numbers"; onTriggered: preferences.apply({coverage_format:"numbers"}) }
                SurfaceAction { skin: ui; objectName: "coverage_percent"; text: ui.t("Проценты")
                    checked: s.coverageFormat==="percent"; onTriggered: preferences.apply({coverage_format:"percent"}) }
                SurfaceAction { skin: ui; objectName: "coverage_both"; text: ui.t("Проценты и строки")
                    checked: s.coverageFormat==="both"; onTriggered: preferences.apply({coverage_format:"both"}) }
            }
        }
    }
    ListView {
        id: list; objectName: "libraryList"; width: parent.width; y: 73+lib.auditHeight; height: parent.height-y; clip: true; model: modList
        reuseItems: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        Connections {
            target: modList
            property string focusedId: ""
            property string anchorId: ""
            property real offset: 0
            function onModelAboutToBeReset() {
                const current = list.currentItem
                focusedId = current ? current.modInfo.id : ""
                const visible = current && current.y >= list.contentY &&
                                current.y + current.height <= list.contentY + list.height
                const anchor = visible ? current : list.itemAt(1, list.contentY + 1)
                anchorId = anchor ? anchor.modInfo.id : ""
                offset = anchor ? anchor.y - list.contentY : 0
            }
            function onModelReset() {
                const focused = modList.rowForId(focusedId)
                if (focused >= 0) list.currentIndex = focused
                Qt.callLater(restorePosition)
            }
            function restorePosition() {
                const anchor = modList.rowForId(anchorId)
                if (anchor < 0) return
                list.forceLayout()
                list.positionViewAtIndex(anchor, ListView.Beginning)
                const item = list.itemAtIndex(anchor)
                if (item) list.contentY = Math.max(list.originY, Math.min(item.y - offset,
                                        list.originY + list.contentHeight - list.height))
            }
        }
        Keys.onReturnPressed: if (currentItem) bridge.openMod(currentItem.modInfo.id)
        Keys.onSpacePressed: if (currentItem) bridge.selectMod(currentItem.modInfo.id,Qt.ControlModifier)
        delegate: Rectangle {
            id: row
            required property var modInfo
            required property int index
            property int sectionHeight: modInfo.sectionStart?30:0
            width: list.width; height: (s.compact?29:54)+sectionHeight
            color: modInfo.selected ? ui.active : hover.hovered ? ui.ghost : ui.panel
            HoverHandler { id: hover }
            Accessible.name: modInfo.name
            Accessible.role: Accessible.ListItem
            Rectangle { width: parent.width; height: row.sectionHeight; visible: height>0; color: ui.ghost
                Txt { x: 12; height: parent.height; text: row.modInfo.sectionStart||""; font.weight: Font.DemiBold; color: ui.blue } }
            Row {
                y: row.sectionHeight
                Txt { width: lib.positionWidth; visible: width>0; height: row.height-row.sectionHeight
                    text: row.modInfo.position||"—"; horizontalAlignment: Text.AlignHCenter; color: ui.muted }
                Repeater {
                    model: 10
                    Item {
                        id: cell
                        required property int index
                        width: lib.col(index); height: row.height-row.sectionHeight; clip: true
                        property var m: row.modInfo
                        Loader {
                            anchors.fill: parent
                            sourceComponent: cell.index===0 ? nameCell : cell.index===2 ? coverageCell : textCell
                        }
                        Component {
                            id: nameCell
                            Item {
                                Rectangle {
                                    x: 10; y: 10; width: 54; height: 34; radius: 6; visible: !s.compact && s.showCovers
                                    color: ui.active; clip: true
                                    Txt { anchors.centerIn: parent; color: ui.blue; text: cell.m.name.slice(0,2).toUpperCase(); font.weight: Font.DemiBold }
                                    Image { anchors.fill: parent; source: cell.m.cover; fillMode: Image.PreserveAspectCrop; cache: false }
                                }
                                Column {
                                    x: s.compact||!s.showCovers?10:74; anchors.verticalCenter: parent.verticalCenter; width: parent.width-x-5
                                    Txt { width: parent.width; height: 19; text: (s.compact&&cell.m.patch?cell.m.role+"    ":"")+cell.m.name; font.weight: Font.DemiBold; color: cell.m.enabled?ui.ink:ui.muted }
                                    Txt { width: parent.width; height: 16; visible: !s.compact; font.pixelSize: 11; color: cell.m.patch?ui.blue:cell.m.glossary?ui.blue:ui.muted
                                        text: (cell.m.steam?"Steam":ui.t("Локальный"))+
                                              ((cell.m.segments||{}).llm?"    LLM "+ui.num(cell.m.segments.llm)+(cell.m.mcpActive?" (MCP "+ui.num(cell.m.mcpActive)+")":""):"")+
                                              (cell.m.llmDrafts?"    "+ui.t("Черновики")+" LLM "+ui.num(cell.m.llmDrafts)+(cell.m.mcpDrafts?" (MCP "+ui.num(cell.m.mcpDrafts)+")":""):"")+(cell.m.patch?"    ↗  "+cell.m.role:cell.m.glossary?"    "+ui.t("Глоссарий")+" +"+ui.num(cell.m.glossary):"") }
                                }
                            }
                        }
                        Component {
                            id: coverageCell
                            Item {
                                Segments { visible: !cell.m.patch; skin: lib.ui; x: 10; anchors.verticalCenter: parent.verticalCenter; height: s.compact?18:24; width: Math.max(0,parent.width-20); values: cell.m.segments }
                                Txt {
                                    visible: cell.m.patch; objectName: "patchCoverage_"+cell.m.id
                                    x: lib.inset; width: parent.width-2*x; height: parent.height
                                    font.pixelSize: width<160?12:13; color: cell.m.patchEligible?ui.blue:ui.muted
                                    wrapMode: s.compact?Text.NoWrap:Text.WordWrap; maximumLineCount: s.compact?1:2
                                    text: visible?ui.patchCoverage(cell.m.patchUsable,cell.m.patchEligible,cell.m.originals):""
                                    HoverHandler { id: patchHover }
                                    HoverHint { skin: lib.ui; hovered: patchHover.hovered; label: ui.patchBreakdown(cell.m.originals)||parent.text }
                                }
                                Txt { visible: cell.m.total<=0; x: 10; height: parent.height; text: "—"; color: ui.muted }
                            }
                        }
                        Component {
                            id: textCell
                            Txt {
                                readonly property bool hasReuse: cell.index===4 && !!cell.m.glossary
                                HoverHandler { id: leftHover }
                                HoverHint { skin: lib.ui; hovered: leftHover.hovered && parent.hasReuse
                                    label: ui.t("Осталось")+" "+ui.num(cell.m.left)+"  −  "+ui.t("Глоссарий")+" "+ui.num(cell.m.glossary)+"  =  "+ui.num(cell.m.left-cell.m.glossary) }

                                leftPadding: lib.inset; rightPadding: lib.inset===5?4:7
                                fontSizeMode: hasReuse?Text.HorizontalFit:Text.FixedSize; minimumPixelSize: 9
                                font.pixelSize: cell.index>=5 || cell.index===1 && lib.inset===5?12:13
                                wrapMode: !s.compact && (cell.index===5 || cell.index===8)?Text.WordWrap:Text.NoWrap
                                maximumLineCount: s.compact?1:2
                                horizontalAlignment: [3,4].includes(cell.index)?Text.AlignRight:Text.AlignLeft
                                color: hasReuse ? ui.blue : cell.index===5 ? (cell.m.suspects?ui.amber:cell.m.group===3?ui.green:cell.m.group===1?ui.red:ui.muted) : cell.index>=8?ui.muted:ui.ink
                                text: ["",cell.m.id,"",ui.num(cell.m.total),hasReuse?ui.num(cell.m.left)+" → "+ui.num(cell.m.left-cell.m.glossary):ui.num(cell.m.left),cell.m.suspects?ui.t("Проверить")+"      "+cell.m.suspects:cell.m.status,ui.formatDate(cell.m.updated),ui.formatDate(cell.m.changed),cell.m.sources?cell.m.sources.split(", ").map(v=>ui.providerTitle(v)).join(", "):"—","•••"][cell.index]
                            }
                        }
                    }
                }
            }
            Rectangle { width: parent.width; height: 1; anchors.bottom: parent.bottom; color: ui.borderColor; opacity: 0.7 }
            Item {
                id: dots
                width: lib.col(9); height: row.height-row.sectionHeight
                x: row.width-width; y: row.sectionHeight
            }
            MouseArea {
                anchors.fill: parent; anchors.topMargin: row.sectionHeight; acceptedButtons: Qt.LeftButton | Qt.RightButton
                preventStealing: true
                property int lastIndex: -1
                onPressed: mouse => {
                    lastIndex=row.index
                    list.currentIndex=row.index; list.forceActiveFocus()
                    if ((mouse.button===Qt.LeftButton && mouse.x<=width-lib.col(9)) || !row.modInfo.selected)
                        bridge.selectMod(row.modInfo.id,mouse.modifiers)
                }
                onPositionChanged: mouse => {
                    if (!(pressedButtons & Qt.LeftButton)) return
                    let p=mapToItem(list.contentItem,mouse.x,mouse.y)
                    let hit=list.itemAt(p.x,p.y)
                    if (hit && hit.index!==lastIndex && hit.modInfo) {
                        lastIndex=hit.index
                        bridge.selectMod(hit.modInfo.id,Qt.ShiftModifier)
                    }
                }
                onClicked: mouse => {
                    if(mouse.button===Qt.RightButton || mouse.x>width-lib.col(9)) {
                        if (menu.visible && menu.key===row.modInfo.id) { menu.close(); return }
                        menu.entry=row.modInfo
                        menu.byButton=mouse.button===Qt.LeftButton
                        if (menu.byButton) menu.popup(dots,-menu.width-2,0)
                        else menu.popup(list,mapToItem(list,mouse.x,mouse.y))
                    }
                }
                onDoubleClicked: mouse => {
                    if (mouse.button!==Qt.LeftButton) return
                    if (mouse.x>width-lib.col(9)) menu.close()
                    else bridge.openMod(row.modInfo.id)
                }
            }
        }
        SurfaceMenu { skin: ui;
            id: menu; width: 282
            property var entry: ({})
            property bool byButton: false
            readonly property string key: entry.id || ""
            readonly property bool patch: !!entry.patch
            readonly property var originals: (entry.originals || []).filter(m=>m.linked)
            readonly property bool ck3Project: !patch && s.game==="ck3"
            closePolicy: Popup.CloseOnEscape | (byButton?Popup.CloseOnPressOutsideParent:Popup.CloseOnPressOutside)
            SurfaceAction { skin: ui; symbol: "overview"; text: ui.t("Открыть"); onTriggered: bridge.openMod(menu.key) }
            SurfaceAction { skin: ui; symbol: "link"; objectName:"showLinked"; visible: !!menu.entry.linked && !menu.patch
                text: ui.t("Показать русификатор"); onTriggered: bridge.showLinked(menu.key) }
            Repeater {
                model: menu.originals
                SurfaceAction { required property var modelData; skin: ui; symbol: "link"
                    text: ui.t("Открыть оригинал")+(menu.originals.length>1?"    "+modelData.name:"")
                    onTriggered: bridge.openMod(modelData.id) }
            }
            MenuSeparator {}
            SurfaceAction { skin: ui; symbol: "lines"; visible: menu.patch; text: ui.t("Строки патча"); onTriggered: bridge.openPatchTab(menu.key,1) }
            SurfaceAction { skin: ui; symbol: "playsets"; visible: menu.patch; text: ui.t("Порядок загрузки"); onTriggered: bridge.openPatchTab(menu.key,2) }
            SurfaceAction { skin: ui; symbol: "translate"; objectName: "menuQuick"; visible: !menu.patch; text: ui.t("Быстрый перевод"); onTriggered: bridge.libraryAction(menu.key,"translate") }
            SurfaceAction { skin: ui; symbol: "settings"; visible: !menu.patch; text: ui.t("Расширенный перевод"); onTriggered: bridge.libraryAction(menu.key,"advanced") }
            SurfaceAction { skin: ui; symbol: "lines"; visible: !menu.patch && ui.progress.selected>1; text: ui.t("Перевести выбранные"); onTriggered: ui.cmd("batch") }
            SurfaceAction { skin: ui; symbol: "link"; visible: !menu.patch; text: ui.t("Найти русификатор"); onTriggered: bridge.libraryAction(menu.key,"lookup") }
            SurfaceAction { skin: ui; symbol: "export"; visible: menu.ck3Project; text: ui.t("Экспорт задания…"); onTriggered: bridge.libraryAction(menu.key,"export") }
            SurfaceAction { skin: ui; symbol: "exchange"; visible: menu.ck3Project; text: ui.t("Импорт результата…"); onTriggered: bridge.libraryAction(menu.key,"import") }
            SurfaceAction { skin: ui; symbol: "diagnostics"; visible: !menu.patch; text: ui.t("Сверить файлы перевода"); onTriggered: bridge.libraryAction(menu.key,"verify") }
            MenuSeparator {}
            SurfaceAction { skin: ui; symbol: "folder"; text: ui.t("Открыть папку"); onTriggered: bridge.openModFolder(menu.key) }
            SurfaceAction { skin: ui; symbol: "folder"; visible: menu.ck3Project; text: ui.t("Открыть папку перевода"); onTriggered: bridge.libraryAction(menu.key,"translationFolder") }
            SurfaceAction { skin: ui; symbol: "exchange"; visible: !!menu.entry.steam; text: ui.t("Открыть в Workshop"); onTriggered: bridge.openWorkshopItem(menu.key) }
            SurfaceAction { skin: ui; symbol: "lines"; objectName: "gameAudit"; visible: s.game==="ck3"
                text: ui.t("Проверить запуск CK3"); onTriggered: { auditPopup.open(); bridge.command("gameAudit") } }
            SurfaceAction { skin: ui; symbol: "refresh"; text: ui.t("Обновить"); onTriggered: bridge.refreshMod(menu.key) }
            SurfaceAction { skin: ui; objectName: "menuVisibility"; text: ui.t(menu.entry.hidden?"Вернуть в библиотеку":"Скрыть из библиотеки")
                onTriggered: bridge.setModHidden(menu.key,!menu.entry.hidden) }
        }
    }
    Column {
        visible: !ui.progress.visible; anchors.centerIn: parent; spacing: 12
        Txt { text: !ui.progress.complete ? ui.t("Поиск модов…") : ui.progress.found ? ui.t("Нет совпадений") : ui.t("Моды не найдены. Проверьте папку модов."); color: ui.muted }
        Btn { width: parent.width; text: ui.progress.found?ui.t("Сбросить"):ui.t("Папка модов"); onClicked: ui.progress.found?lib.reset():ui.cmd("folder") }
    }
}
