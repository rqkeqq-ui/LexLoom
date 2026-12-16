import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: hub
    objectName: "patchHub"
    required property var ui
    property var s: ui.s
    property bool mine: false
    readonly property int owned: (s.myPublications||[]).filter(r=>r.ownerConfirmed).length
    property string query: search.text.toLowerCase().trim()
    readonly property bool installedOnly: scope.currentIndex===5
    readonly property var installed: installedOnly?(s.installedPatches||[]).filter(p=>
        (!query || (p.name+" "+p.id).toLowerCase().includes(query))).sort((a,b)=>a.name.localeCompare(b.name)):[]
    readonly property int candidateCount: (s.hubRows||[]).reduce((sum,r)=>sum+r.matches.length,0)
    property string pinned: ""
    onPinnedChanged: notice=""
    property bool byName: false
    property string numericField: "remaining"
    readonly property string sortField: byName?"name":numericField
    property bool ascending: byName
    function sortBy(field) {
        const keep = selected.id
        const next = field===sortField ? !ascending : field==="name"
        if(field!=="name") numericField=field
        byName=field==="name"
        ascending=next
        const index=rows.findIndex(r=>r.id===keep)
        if(index>=0) list.currentIndex=index
        list.positionViewAtBeginning()
    }
    function ordered(source) {
        const field=sortField, sign=ascending?1:-1
        // Keep the existing order within ties as search results arrive.
        return source.map((row,index)=>({row,index})).sort((a,b)=>{
            const diff=field==="name"?a.row.name.localeCompare(b.row.name):
                       (a.row[field]||0)-(b.row[field]||0)
            return sign*diff || a.index-b.index
        }).map(item=>item.row)
    }
    component SortHeader: AbstractButton {
        required property string field
        required property string caption
        objectName:"hubSort_"+field
        readonly property bool active: hub.sortField===field
        hoverEnabled:true
        Layout.preferredHeight:30
        Accessible.name:caption
        onClicked:hub.sortBy(field)
        background:Rectangle { radius:5; color:parent.hovered||parent.visualFocus?ui.active:"transparent" }
        contentItem:Label {
            leftPadding:parent.field==="name"?10:0
            horizontalAlignment:parent.field==="name"?Text.AlignLeft:Text.AlignHCenter
            color:parent.active?ui.blue:ui.muted
            text:parent.caption+(parent.active?(hub.ascending?" ↑":" ↓"):"")
            fontSizeMode:Text.HorizontalFit; minimumPixelSize:10
        }
    }
    property string notice: ""
    readonly property var allRows: (s.hubRows||[]).concat(s.hubExtras||[])
    readonly property var searchable: rows.filter(r=>r.search_url && r.remaining)
    readonly property int checkedCount: searchable.filter(r=>r.checked).length
    function status(r) {
        if (r.excluded) return r.excluded
        if (s.hubSearching && s.hubCurrent===r.id) return ui.t("Идёт поиск…")
        if (r.warning) return r.warning
        if (!r.search_url) return ui.t("Локальный")
        return r.checked?ui.t("В Steam совпадений не найдено"):ui.t("Не проверено")
    }
    property var filtered: (scope.currentIndex===4?allRows:(s.hubRows||[])).filter(r=>
        (!query || (r.name+" "+r.id).toLowerCase().includes(query)) &&
        [r.remaining>0,r.translated===0,!!r.linked,r.matches.length>0,true][scope.currentIndex])
    property var rows: ordered(filtered)
    onRowsChanged: {
        if(!list || !pinned || !rows.length) return
        const n = rows.findIndex(r=>r.id===pinned)
        if(n>=0 && list.currentIndex!==n) list.currentIndex=n
        notice=n<0?ui.t("Выбранный мод вне фильтра"):""
    }
    Timer {
        id:delay; interval:500
        onTriggered: if(hub.visible && autoFind.checked && !picker.visible && !hub.mine && !s.hubSearching && selected.search_url && !selected.checked && !selected.warning)
            bridge.findPatches([selected.id])
    }
    onSelectedChanged: if(delay && visible && !returnTo) delay.restart()
    property var selected: rows[list.currentIndex]||({})
    property var returnTo: null
    function openDetails(mid) {
        delay.stop()
        returnTo={source:selected.id, left:list.contentY, candidate:mid, right:matches.contentY}
        if (mid) bridge.hubPatch(selected.id,mid)
        else bridge.libraryAction(selected.id,"lookup")
    }
    onVisibleChanged: if (visible && returnTo) Qt.callLater(restoreSelection)
    function restoreSelection() {
        if (!visible || !returnTo) return
        const index=rows.findIndex(r=>r.id===returnTo.source)
        if (index>=0) {
            list.currentIndex=index
            list.contentY=Math.max(0,Math.min(returnTo.left,list.contentHeight-list.height))
            const candidate=selected.matches.findIndex(m=>m.mod_id===returnTo.candidate)
            if (candidate>=0) matches.currentIndex=candidate
            matches.contentY=Math.max(0,Math.min(returnTo.right,matches.contentHeight-matches.height))
        }
        returnTo=null
    }
    property var publicIds: searchable.filter(r=>!r.checked).map(r=>r.id)
    component Badge: Rectangle {
        required property string label
        implicitWidth: Math.min(hub.width/4,tag.implicitWidth+24); implicitHeight:36; radius:8; color:hub.ui.ghost
        Label { id:tag; anchors.centerIn:parent; width:parent.width-18; text:parent.label; horizontalAlignment:Text.AlignHCenter }
    }
    component Label: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: hub.ui.ink
        textFormat: Text.PlainText; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Btn: ControlButton { ui: hub.ui; Layout.preferredHeight: 36; Layout.preferredWidth: 154 }
    component Panel: Rectangle { radius: 11; border.color: hub.ui.borderColor; color: hub.ui.panel }
    Popup {
        id: picker
        anchors.centerIn: Overlay.overlay
        width:Math.min(750,hub.width-24); height:Math.min(702,hub.height-24)
        padding:20; modal:true; focus:true
        background:Panel {}
        function show(results, repeat=false) {
            delay.stop()
            selection.results=results
            const items=[]
            if(results) {
                selection.uninstalledOnly=false
                selection.chosenOnly=false
                selection.expanded=[]
                selection.autoUsed=false
            } else {
                const allowed=new Set(repeat?hub.searchable.map(r=>r.id):hub.publicIds)
                for(const r of hub.rows) if(allowed.has(r.id))
                    items.push({key:r.id,id:r.id,name:r.name,remaining:r.remaining})
            }
            selection.choices=items
            selection.keys=results?selection.validKeys(selection.savedKeys):selection.choices.map(x=>x.key)
            choiceList.positionViewAtBeginning()
            open()
        }
        contentItem:ColumnLayout {
            id:selection; objectName:"patchScope"; spacing:12
            property bool results:false
            property var choices:[]
            property var keys:[]
            property var savedKeys:[]
            property var automaticKeys:[]
            property bool autoUsed:false
            onKeysChanged: {
                if(results) savedKeys=keys
                if(!keys.length) chosenOnly=false
            }
            readonly property var states:workshopAccount.data.states
            onStatesChanged: if(results && keys.length) keys=validKeys(keys)
            function validKeys(values) {
                const allowed=new Set()
                for(const r of hub.s.hubRows) for(const m of r.matches)
                    if(available(m)) allowed.add(r.id+"/"+m.mod_id)
                return values.filter(k=>allowed.has(k))
            }
            property bool uninstalledOnly:false
            property bool chosenOnly:false
            property var expanded:[]
            readonly property var visibleGroups: hub.ordered(hub.s.hubRows||[])
                .filter(r=>(r.matches.length || r.checked || r.warning || r.remaining) && (!uninstalledOnly || !r.matches.some(subscribed))
                    && (!chosenOnly || r.matches.some(m=>available(m) && keys.includes(r.id+"/"+m.mod_id))))
            readonly property var groups: visibleGroups.filter(r=>r.matches.length)
                .concat(visibleGroups.filter(r=>!r.matches.length))
            readonly property int groupCount:groups.length
            readonly property int visibleCount:groups.reduce((n,r)=>n+1+(expanded.includes(r.id)?r.matches.length:0),0)
            function expandGroup(id) {
                expanded=expanded.includes(id)?expanded.filter(x=>x!==id):expanded.concat([id])
            }
            function subscribed(m) {
                const state=states[hub.s.appId+"/"+m.mod_id]
                return m.installed || state==="already" || state==="subscribed" ||
                    ((!state || state==="unknown") && (hub.s.clientSubscriptions||[]).includes(m.mod_id))
            }
            function available(m) {
                const state=states[hub.s.appId+"/"+m.mod_id]
                return !subscribed(m) && (!state || state==="absent" || state==="unsubscribed")
                    && /^[1-9][0-9]{0,19}$/.test(m.mod_id)
            }
            function selectSuitable() {
                updateSelection(false)
                if (keys.length) {
                    expanded=Array.from(new Set(keys.map(k=>k.split("/")[0])))
                    const first=groups.findIndex(g=>expanded.includes(g.id))
                    if(first>=0) groupList.positionViewAtIndex(first,ListView.Beginning)
                }
            }
            function installation(m) {
                return m.installed?ui.t("Установлен"):subscribed(m)?ui.t("Подписка оформлена"):""
            }
            Connections {
                target:hub
                function onSChanged() {
                    if(!selection.results || !selection.keys.length || hub.s.hubLoading) return
                    const valid=selection.validKeys(selection.keys)
                    if(valid.length!==selection.keys.length) selection.keys=valid
                }
            }
            function updateSelection(keepOnly) {
                const picks=validKeys(keys.filter(k=>!automaticKeys.includes(k)))
                const selected=[]
                const occupied=new Set(picks.map(k=>k.split("/")[0]))
                for(const r of hub.s.hubRows) {
                    if(occupied.has(r.id) || r.matches.some(subscribed) || r.warning) continue
                    const candidates=r.matches.filter(m=>available(m) && !m.conflict && m.dependency &&
                        m.compatibility!=="different" && bridge.patchDateFits(r.workshopDate||"",m.modified||"",age.value))
                    // Steam dates are ISO calendar days. Older alternatives must
                    // never displace a unique newest match as the range widens.
                    candidates.sort((a,b)=>b.modified.localeCompare(a.modified))
                    if(!candidates.length || (candidates.length>1 && candidates[0].modified===candidates[1].modified)) continue
                    const key=r.id+"/"+candidates[0].mod_id
                    if(!keepOnly || automaticKeys.includes(key)) selected.push(key)
                }
                autoUsed=!keepOnly && selected.length===0
                automaticKeys=selected
                keys=picks.concat(selected)
            }
            function url(id) { return "https://steamcommunity.com/sharedfiles/filedetails/?id="+id }
            function detail(m) { return describe(m,false) }
            function describe(m, compact) {
                const state=m.conflict?"Другая зависимость":m.compatibility==="different"?"Другая версия":
                    m.older?"Старее оригинала":m.recommended?"Рекомендуется":m.dependency?"Зависимость подтверждена":"Проверить совместимость"
                return [m.own?ui.t("Моя публикация"):"",compact?"":installation(m),
                    m.active===true?ui.t("Активен"):m.active===false?ui.t("Отключён"):"",
                    ui.t(state),m.dependency && state!=="Зависимость подтверждена"?ui.t("Зависимость подтверждена"):"",
                    m.recommended?ui.t("Версия и ключи совпадают"):"",
                    m.modified?ui.formatDate(m.modified):""].filter(Boolean).join("    ")
            }
            function pickedIds(forSubscription) {
                if(!results) return []
                const set=new Set(keys)
                const ids=new Set()
                for(const r of hub.s.hubRows) for(const m of r.matches)
                    if(available(m) && (!forSubscription || !m.conflict) && set.has(r.id+"/"+m.mod_id))
                        ids.add(m.mod_id)
                return Array.from(ids)
            }
            readonly property var subscribeIds:pickedIds(true)
            readonly property string links:pickedIds(false).map(id=>url(id)).join("\n")
            function toggle(key) {
                if(!results) { keys=keys.includes(key)?keys.filter(x=>x!==key):keys.concat([key]); return }
                const id=key.split("/")[0]
                const group=groups.find(g=>g.id===id)
                if(!group || !group.matches.some(m=>available(m) && key===id+"/"+m.mod_id)) return
                autoUsed=false
                automaticKeys=automaticKeys.filter(k=>!k.startsWith(id+"/"))
                const rest=keys.filter(k=>!k.startsWith(id+"/"))
                keys=keys.includes(key)?rest:rest.concat([key])
            }
            RowLayout {
                Label { Layout.fillWidth:true; font.pixelSize:20; font.weight:Font.DemiBold
                    text:ui.t(selection.results?"Результаты подбора":"Подобрать русификаторы") }
                Badge { label:ui.t("Выбрано")+" "+ui.num(selection.keys.length)+(selection.results?"":" / "+ui.num(selection.choices.length)) }
            }
            Label { Layout.fillWidth:true; wrapMode:Text.Wrap; color:ui.muted; elide:Text.ElideNone
                text:selection.results?ui.t("В списке")+" "+selection.groupCount+"    "+ui.t("Модов с вариантами")+" "+hub.s.hubRows.filter(r=>r.matches.length).length+
                     "    "+ui.t("Вариантов")+" "+hub.candidateCount+"    "+ui.t("Выбирается самый свежий подтверждённый вариант. При равных датах выберите вручную."):ui.t(
                    "Steam получит названия выбранных модов и ID игры. Поиск не оформляет подписку. После перезапуска поиск продолжится автоматически.") }
            RowLayout {
                Btn { visible:!selection.results; text:ui.t("Выбрать все"); onClicked:selection.keys=selection.choices.map(x=>x.key) }
                Btn { objectName:"onlyMissing"; visible:selection.results; chosen:selection.uninstalledOnly
                    Layout.preferredWidth:275; text:ui.t("Без установленного русификатора")
                    onClicked:{ selection.chosenOnly=false; selection.uninstalledOnly=!selection.uninstalledOnly } }
                Btn { objectName:"onlyChosen"; visible:selection.results; chosen:selection.chosenOnly; enabled:selection.keys.length>0
                    Layout.preferredWidth:164; text:ui.t("Только с выбором")
                    onClicked:{ selection.uninstalledOnly=false; selection.chosenOnly=!selection.chosenOnly } }
                Btn { text:ui.t("Снять все"); onClicked:{ selection.keys=[]; selection.automaticKeys=[]; selection.autoUsed=false } }
                Item { Layout.fillWidth:true }
            }
            RowLayout {
                visible:selection.results
                Label { Layout.fillWidth:true; text:age.value===0?ui.t("Только новее оригинала")+"    "+ui.t("Месяцев"):ui.t("Допустимое отставание, мес.") }
                SpinBox {
                    onValueChanged: {
                        selection.autoUsed=false
                        if(selection.results && selection.automaticKeys.length) selection.updateSelection(true)
                    }
                    id:age; objectName:"patchMonths"; from:0; to:120; editable:true
                    Layout.preferredWidth:124; Layout.preferredHeight:34
                    palette.base:ui.panel; palette.button:ui.ghost; palette.text:ui.ink; palette.buttonText:ui.ink
                    background:Panel {}
                }
                Btn { objectName:"selectSuitable"; Layout.preferredWidth:232; text:ui.t("Выбрать подходящие")
                    onClicked:selection.selectSuitable() }
            }
            Label {
                visible:selection.results && selection.autoUsed
                Layout.fillWidth:true; wrapMode:Text.Wrap; color:ui.muted
                text:ui.t("Нет новых вариантов с подтверждённой зависимостью и подходящими датами Steam.")
            }
            ListView {
                id:choiceList; visible:!selection.results; clip:true; Layout.fillWidth:true; Layout.fillHeight:true
                model:selection.choices; spacing:4
                ScrollBar.vertical:ScrollBar {}
                delegate:Rectangle {
                    id:option; required property var modelData
                    readonly property bool picked:selection.keys.includes(modelData.key)
                    width:choiceList.width-12; height:60; radius:8
                    color:picked?ui.active:hit.containsMouse?ui.ghost:ui.panel
                    Label { x:13; anchors.verticalCenter:parent.verticalCenter; font.pixelSize:18
                        color:option.picked?ui.blue:ui.muted; text:option.picked?"☑":"☐" }
                    Label { x:46; y:8; width:parent.width-60; font.weight:Font.DemiBold
                        text:option.modelData.name+"     "+option.modelData.id }
                    Label { x:46; y:32; width:parent.width-60; color:ui.muted
                        text:ui.t("Осталось")+"    "+ui.num(option.modelData.remaining) }
                    MouseArea { id:hit; anchors.fill:parent; hoverEnabled:true; cursorShape:Qt.PointingHandCursor
                        onClicked:selection.toggle(option.modelData.key) }
                }
            }
            ListView {
                id:groupList; visible:selection.results; clip:true; spacing:6
                Layout.fillWidth:true; Layout.fillHeight:true
                model:visible?selection.groupCount:0
                ScrollBar.vertical:ScrollBar {}
                delegate:Column {
                    id:group
                    required property int index
                    readonly property var info:selection.groups[index]||({matches:[]})
                    readonly property bool expanded:selection.expanded.includes(info.id)
                    readonly property var chosen:info.matches.find(m=>selection.keys.includes(info.id+"/"+m.mod_id))
                    readonly property var installed:info.matches.find(m=>m.installed)||info.matches.find(m=>selection.subscribed(m))
                    readonly property var best:info.matches.find(m=>m.recommended)
                    width:groupList.width-12; spacing:3
                    Row {
                        width:parent.width; spacing:6
                        AbstractButton {
                            id:header
                            objectName:"resultGroup_"+group.info.id
                            width:parent.width-(resultOriginal.visible?resultOriginal.width+parent.spacing:0); height:group.info.matches.length?78:58; hoverEnabled:true; padding:8
                            enabled:group.info.matches.length>0; onClicked:selection.expandGroup(group.info.id)
                            background:Rectangle { radius:8; color:header.hovered?ui.active:ui.ghost
                                border.width:header.visualFocus?2:1
                                border.color:group.chosen?ui.accent:group.installed?ui.green:group.info.own?"#b68b35":header.visualFocus?ui.accent:ui.borderColor }
                            contentItem:Column {
                                Label { width:parent.width; font.weight:Font.DemiBold
                                    text:(group.info.matches.length?(group.expanded?"⌄   ":"›   "):"")+(group.info.name||"")+"     "+group.info.matches.length+
                                         (group.info.own?"     "+ui.t("Моя публикация"):"") }
                                Label { width:parent.width; font.pixelSize:13
                                    visible:group.info.matches.length>0
                                    objectName:"resultStatus_"+group.info.id
                                    font.weight:Font.DemiBold
                                    color:group.chosen?ui.blue:group.installed?ui.green:ui.muted
                                    text:[group.chosen?ui.t("Выбрано")+"  "+group.chosen.mod_name:"",
                                          group.installed?selection.installation(group.installed)+"  "+group.installed.mod_name:""].filter(Boolean).join("     ")||ui.t("Нет выбора") }
                                Label { width:parent.width; color:group.best?ui.green:ui.muted; font.pixelSize:12
                                    text:group.info.warning || (group.best?group.best.mod_name+"    "+selection.detail(group.best):
                                        group.installed?selection.describe(group.installed,true):group.chosen?selection.describe(group.chosen,true):
                                        (group.info.matches.length?ui.t("Проверить совместимость"):hub.status(group.info))) }
                            }
                        }
                        WorkshopLink {
                            id:resultOriginal
                            objectName:"resultOriginal_"+itemId
                            ui:hub.ui; itemId:group.info.id||""
                            width:group.width<550?38:118; height:36
                            y:(header.height-height)/2
                            Accessible.name:title+"    "+(group.info.name||"")
                        }
                    }
                    Repeater {
                        model:group.expanded?group.info.matches:[]
                        delegate:Rectangle {
                            id:candidate
                            required property var modelData
                            readonly property string key:group.info.id+"/"+modelData.mod_id
                            readonly property bool selected:selection.keys.includes(key)
                            x:14; width:group.width-14; height:68; radius:7
                            color:selected?ui.active:pick.hovered?ui.ghost:ui.panel
                            border.width:pick.visualFocus?2:1
                            border.color:selected?ui.accent:selection.subscribed(modelData)?ui.green:modelData.own?"#b68b35":pick.visualFocus?ui.accent:ui.borderColor
                            AbstractButton {
                                id:pick; objectName:"pick_"+candidate.key
                                x:10; y:6; width:parent.width-(groupLink.visible?284:20); height:56; hoverEnabled:true
                                enabled:selection.available(candidate.modelData)
                                onClicked:selection.toggle(candidate.key)
                                contentItem:Column {
                                    Label { width:parent.width; font.weight:candidate.selected?Font.Bold:Font.Normal
                                        color:candidate.selected?ui.blue:selection.subscribed(candidate.modelData)?ui.green:ui.ink
                                        text:(pick.enabled?(candidate.selected?ui.t("Выбрано")+"    ":"☐   "):selection.subscribed(candidate.modelData)?"✓   ":"")+candidate.modelData.mod_name }
                                    Label { width:parent.width; color:candidate.modelData.conflict?ui.red:ui.muted; font.pixelSize:12
                                        text:(candidate.modelData.installed?ui.t("Строк в патче")+" "+ui.num(candidate.modelData.patch)+"    "+
                                            ui.patchCoverage(candidate.modelData.usable,candidate.modelData.eligible)+"    ":"")+selection.detail(candidate.modelData) }
                                }
                            }
                            WorkshopLink { id:groupLink; ui:hub.ui; itemId:candidate.modelData.mod_id
                                objectName:"groupWorkshop_"+itemId; width:120; height:34; x:parent.width-270; y:17 }
                            WorkshopButton { ui:hub.ui; installed:selection.subscribed(candidate.modelData); itemId:candidate.modelData.mod_id; width:134; height:34; x:parent.width-142; y:17
                                visible:groupLink.visible && !candidate.modelData.conflict }
                        }
                    }
                }
            }
            Label { visible:selection.results && !selection.groupCount; Layout.alignment:Qt.AlignHCenter
                text:ui.t("Нет модов в выборке"); color:ui.muted }
            TextEdit { id:clipboard; visible:false; textFormat:TextEdit.PlainText }
            RowLayout {
                Btn { text:ui.t("Закрыть"); onClicked:picker.close() }
                Item { Layout.fillWidth:true }
                Btn { objectName:"subscribePicked"; visible:selection.results; primary:true; enabled:selection.subscribeIds.length>0 && !workshopAccount.data.busy
                    Layout.preferredWidth:188; text:ui.t("Подписаться")+"  "+selection.subscribeIds.length
                    onClicked:{ picker.close(); bridge.workshopAction(selection.subscribeIds,"subscribe") } }
                Btn { objectName:"confirmPatchSearch"; primary:!selection.results; Layout.preferredWidth:240
                    enabled:selection.results?!!selection.links:selection.keys.length>0 && !hub.s.hubLoading && !hub.s.hubSearching
                    text:ui.t(selection.results?"Скопировать ссылки":"Начать поиск")
                    onClicked:{
                        if(selection.results) {
                            clipboard.text=selection.links
                            clipboard.selectAll(); clipboard.copy(); clipboard.deselect()
                            hub.notice=ui.t("Ссылки скопированы")
                        } else {
                            hub.notice=""
                            bridge.findPatches(selection.keys)
                        }
                        picker.close()
                    }
                }
            }
        }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 20; spacing: 12
        RowLayout {
            Label { text: ui.t(s.target==="russian"?"Русификаторы":"Переводы"); font.pixelSize: 23; font.bold: true }
            Badge { label:s.gameName||s.game.toUpperCase() }
            Badge { visible:!!s.setName; label:s.setName||"" }
            Badge { visible:!mine; label:ui.t("В списке")+" "+ui.num(hub.installedOnly?hub.installed.length:rows.length)+(hub.installedOnly?"":" / "+ui.num(hub.allRows.length)) }
            Badge { objectName:"ownerCount"; visible:mine; label:ui.t("Подтверждено")+"  "+ui.num(hub.owned) }
            Badge { objectName:"unconfirmedCount"; visible:mine; label:ui.t("Не проверено")+"  "+ui.num(s.myPublications.length-hub.owned) }
            Item { Layout.fillWidth:true }
            Btn { objectName:"pausePatchSearch"; visible:!mine && s.hubSearching; Layout.preferredWidth:154
                text:ui.t(s.hubPaused?"Продолжить":"Пауза"); onClicked:bridge.pausePatchSearch() }
            Btn { objectName:"patchResults"; visible:!mine && (hub.candidateCount>0 || s.hubRows.some(r=>r.warning||r.checked)); Layout.preferredWidth:206
                text:ui.t("Вариантов")+"   "+hub.candidateCount; onClicked:picker.show(true) }
        }
        RowLayout {
            Btn { chosen:!mine; symbol:"search"; text:ui.t("Поиск русификаторов"); Layout.preferredWidth:202
                onClicked:hub.mine=false }
            Btn { objectName:"myPatches"; visible:s.game==="ck3"; chosen:mine; Layout.preferredWidth:192
                text:ui.t("Мои русификаторы"); symbol:"export"
                onClicked:{ if(!hub.mine) { hub.mine=true; bridge.authorSection("","overview",0); bridge.myPatches(false) } } }
            Item { Layout.fillWidth:true
                Layout.preferredHeight:36; Layout.leftMargin:10; Layout.rightMargin:10
                Column {
                    visible:!hub.mine && (s.hubSearching || s.hubLoading || hub.searchable.length>0)
                    anchors.verticalCenter:parent.verticalCenter; width:parent.width; spacing:4
                    Label {
                        objectName:"patchProgress"; width:parent.width
                        color:s.hubSearching?ui.ink:ui.muted
                        text:s.hubLoading?ui.t("Загрузка…"):s.hubSearching?
                            s.hubNotice:
                            (width<195?"":ui.t("Проверено модов")+"  ")+hub.checkedCount+" / "+hub.searchable.length
                    }
                    Rectangle {
                        visible:s.hubSearching; width:parent.width; height:4; radius:2; color:ui.ghost
                        Rectangle { height:4; radius:2; color:ui.blue
                            width:parent.width*(s.hubDone||0)/Math.max(1,s.hubTotal||0) }
                    }
                }
            }
            Btn { objectName:"syncMyPatches"; visible:mine || !s.hubSearching; text: ui.t(mine?"Синхронизация Steam":"Обновить"); symbol: "refresh"; Layout.preferredWidth:mine || hub.width>=1080?194:132
                enabled: !s.hubSearching && !s.hubLoading && !s.mineLoading
                onClicked: mine?bridge.syncMyPatches():updates.toggleMenu()
                SurfaceMenu { id:updates; skin:hub.ui; y:parent.height; width:270
                    SurfaceAction { skin:hub.ui; text:ui.t("Обновить список")
                        onTriggered:ui.cmd("patchHub") }
                    SurfaceAction { objectName:"refreshPatchDates"; skin:hub.ui; text:ui.t("Обновить даты")
                        enabled:hub.rows.some(r=>r.matches.length && r.search_url)
                        onTriggered:{ hub.notice=""; bridge.refreshPatchDates(hub.rows.map(r=>r.id)) } }
                    SurfaceAction { objectName:"repeatPatchSearch"; skin:hub.ui; text:ui.t("Искать заново")+"   "+hub.searchable.length
                        enabled:hub.searchable.length>0; onTriggered:picker.show(false,true) }
                }
            }
            Btn { objectName:"findAllPatches"; visible:!mine && (!hub.installedOnly || s.hubSearching); primary:true; Layout.preferredWidth: s.hubSearching?202:hub.width>=1080?252:198
                text: s.hubSearching?ui.t("Остановить")+"  "+s.hubDone+" / "+s.hubTotal:ui.t("Искать для модов")+"  "+publicIds.length
                enabled: s.hubSearching || (!s.hubLoading && publicIds.length>0)
                onClicked: if(s.hubSearching) bridge.findPatches([]); else picker.show(false) }
        }
        RowLayout {
            visible: !hub.mine
            ClearableSearch { id: search; objectName:"hubSearch"; clearName:"hubClear"; skin: ui; Layout.fillWidth: true; Layout.preferredHeight: 36; placeholderText:ui.t("Название мода или ID") }
            Btn { id:autoFind; visible:!hub.installedOnly; checkable:true; chosen:checked; text:ui.t("Автопоиск"); symbol:"search"
                onClicked:delay.restart()
                HoverHint { skin:hub.ui; hovered:autoFind.hovered; label:ui.t("При выборе отправлять название и ID мода в Steam") } }
            Choice { id:scope; objectName:"hubFilter"; skin:ui; Layout.preferredWidth:250; Layout.preferredHeight:36
                model:["Не хватает строк","Без перевода","Связан перевод","Найдены в Steam","Все моды","Установленные переводы"].map(v=>ui.t(v)) }
        }
        ListView {
            id:installedList; visible:!hub.mine && hub.installedOnly
            Layout.fillHeight:true; Layout.fillWidth:true; clip:true; spacing:8
            model:hub.installed
            ScrollBar.vertical: ScrollBar {}
            delegate:Panel {
                id:localPatch; required property var modelData
                width:installedList.width-12; height:Math.max(82,info.implicitHeight+24)
                RowLayout {
                    anchors.fill:parent; anchors.margins:12; spacing:6
                    ColumnLayout {
                        id:info; Layout.fillWidth:true; spacing:4
                        Label { Layout.fillWidth:true; font.weight:Font.DemiBold
                            text:localPatch.modelData.name+"    "+localPatch.modelData.id }
                        Label { objectName:"installedCoverage_"+localPatch.modelData.id
                            Layout.fillWidth:true; color:ui.blue; font.pixelSize:13
                            text:ui.t("Строк в патче")+"   "+ui.num(localPatch.modelData.all)+"        "+
                                 ui.patchCoverage(localPatch.modelData.usable,localPatch.modelData.eligible,localPatch.modelData.originals) }
                        Label { Layout.fillWidth:true; color:ui.muted; visible:localPatch.modelData.originals.length>0
                            wrapMode:Text.Wrap; elide:Text.ElideNone; font.pixelSize:12
                            text:localPatch.modelData.originals.length===1 ? localPatch.modelData.originals[0].name :
                                 ui.patchBreakdown(localPatch.modelData.originals) }
                    }
                    Btn { objectName:"installedCard_"+localPatch.modelData.id; text:ui.t("Открыть карточку")
                        enabled:!s.hubSearching && !s.busy; onClicked:bridge.hubPatch("",localPatch.modelData.id) }
                    WorkshopLink { id:installedLink; ui:hub.ui; itemId:localPatch.modelData.steam?localPatch.modelData.id:""
                        objectName:"installedWorkshop_"+itemId; Layout.preferredWidth:120; Layout.preferredHeight:36 }
                    WorkshopButton { ui:hub.ui; installed:true; itemId:installedLink.itemId; visible:installedLink.visible
                        Layout.preferredWidth:134; Layout.preferredHeight:36 }
                }
            }
            Label { anchors.centerIn:parent; visible:!installedList.count; color:ui.muted
                text:ui.t(s.hubLoading?"Загрузка…":"Нет модов в выборке") }
        }
        RowLayout {
            visible: !hub.mine && !hub.installedOnly; Layout.fillHeight: true; spacing: 14
            Panel {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 540
                ColumnLayout {
                    anchors.fill:parent; anchors.margins:12; spacing:6
                    RowLayout {
                        Layout.fillWidth:true; spacing:0
                        SortHeader { field:"name"; caption:ui.t("Мод"); Layout.fillWidth:true }
                        SortHeader { field:"eligible"; caption:ui.t("Всего"); Layout.preferredWidth:70 }
                        SortHeader { field:"remaining"; caption:ui.t("Осталось"); Layout.preferredWidth:86 }
                    }
                    ListView {
                        id:list; objectName:"hubList"; Layout.fillWidth:true; Layout.fillHeight:true; clip:true; model:hub.rows.length
                        onCurrentIndexChanged: if(hub.rows[currentIndex]) hub.pinned=hub.rows[currentIndex].id
                        ScrollBar.vertical: ScrollBar {}
                        delegate: Rectangle {
                            id:entry
                            readonly property var localMatch:(modelData.matches||[]).find(m=>m.installed)||(modelData.matches||[]).find(m=>selection.subscribed(m))
                            readonly property var modelData: hub.rows[index]||({})
                            required property int index
                            width:list.width; height:62; radius:7
                            border.color:entry.modelData.own?"#b68b35":"transparent"
                            color:list.currentIndex===index?ui.active:hit.containsMouse?ui.ghost:"transparent"
                            Rectangle { x:6; y:7; height:48; width:48; radius:6; color:ui.ghost
                                Label { anchors.centerIn:parent; text:(entry.modelData.name||"").slice(0,1); color:ui.muted }
                                Image { anchors.fill:parent; source:entry.modelData.cover||""; fillMode:Image.PreserveAspectCrop; clip:true; mipmap:true } }
                            Label { x:64; y:6; width:parent.width-(originalLink.visible?248:212); font.weight:Font.DemiBold; text:entry.modelData.name||"" }
                            Label { x:parent.width-144; width:56; horizontalAlignment:Text.AlignRight; y:6; text:ui.num(entry.modelData.eligible) }
                            Label { anchors.right:parent.right; anchors.rightMargin:12; y:6; color:ui.amber; text:ui.num(entry.modelData.remaining) }
                            Rectangle { x:64; y:30; width:Math.max(1,parent.width-78); height:4; radius:2; color:ui.borderColor
                                Row { height:4; width:parent.width
                                    Rectangle { height:4; width:parent.width*((entry.modelData.translated||0)/Math.max(1,entry.modelData.eligible||1)); color:ui.green }
                                    Rectangle { height:4; width:parent.width*((entry.modelData.stale||0)/Math.max(1,entry.modelData.eligible||1)); color:ui.amber }
                                } }
                            Label { x:64; y:37; width:parent.width-76; color:entry.localMatch?ui.green:entry.modelData.warning?ui.red:ui.muted; font.pixelSize:12
                                text:entry.modelData.excluded||ui.coverage(entry.modelData.translated,entry.modelData.eligible)+"     "+
                                    (s.hubSearching && s.hubCurrent===entry.modelData.id?ui.t("Идёт поиск…"):
                                    entry.localMatch?"✓  "+selection.installation(entry.localMatch)+"    "+entry.localMatch.mod_name:
                                    entry.modelData.own?ui.t("Моя публикация"):entry.modelData.warning||entry.modelData.linked_name||(entry.modelData.checked?"Steam  "+entry.modelData.matches.length:hub.status(entry.modelData))) }
                            MouseArea { id:hit; anchors.fill:parent; hoverEnabled:true; onClicked:{ hub.pinned=entry.modelData.id; list.currentIndex=entry.index; hub.notice="" } }
                            WorkshopLink { id:originalLink; ui:hub.ui; itemId:entry.modelData.id||""
                                objectName:"hubOriginal_"+itemId; x:parent.width-181; y:2; height:26; width:32; flat:true }
                            HoverHint { skin:hub.ui; hovered:hit.containsMouse; label:entry.modelData.name||"" }
                        }
                        Label { anchors.centerIn:parent; visible:!list.count; text:ui.t(s.hubLoading?"Загрузка…":"Нет модов в выборке"); color:ui.muted }
                    }
                }
            }
            Panel {
                Layout.fillWidth:true; Layout.fillHeight:true; Layout.preferredWidth:590
                ColumnLayout {
                    anchors.fill:parent; anchors.margins:16; spacing:10; visible:!!hub.selected.id
                    RowLayout {
                        Image { Layout.preferredWidth:78; Layout.preferredHeight:54; fillMode:Image.PreserveAspectCrop; clip:true; mipmap:true
                            visible:!!source.toString(); source:hub.selected.cover||"" }
                        ColumnLayout {
                            Label { Layout.fillWidth:true; font.pixelSize:18; font.bold:true; text:hub.selected.name||"" }
                            Label { Layout.fillWidth:true; color:ui.muted; text:ui.formatDate(hub.selected.modified)+"    "+ui.t("Переведено")+"  "+ui.num(hub.selected.translated)+" / "+ui.num(hub.selected.eligible)+
                                (hub.selected.searchedOn?"    "+ui.t("Последний поиск")+"  "+ui.formatDate(hub.selected.searchedOn):"") }
                        }
                    }
                    Label { Layout.fillWidth:true; color:ui.muted; text:ui.t("Заглушки")+"  "+ui.num(hub.selected.placeholder)+"         "+
                        ui.t("Устарело")+"  "+ui.num(hub.selected.stale)+"         "+ui.t("Нет перевода")+"  "+ui.num(hub.selected.missing) }
                    Label { Layout.fillWidth:true; visible:!!hub.selected.linked; color:ui.green
                        text:[hub.selected.linked_name,ui.formatDate(hub.selected.linked_date),ui.t("Используется строк")+" "+ui.num(hub.selected.external)].join("       ") }
                    RowLayout {
                        Layout.fillWidth:true
                        Btn { id:originalCard; objectName:"hubOriginalCard"
                            readonly property string itemId:hub.selected.id||""
                            enabled:/^[1-9][0-9]{0,19}$/.test(itemId)
                            text:"Workshop"; symbol:"link"; Layout.preferredWidth:110
                            Accessible.name:ui.t("Открыть в Steam Workshop")+"   "+(hub.selected.name||"")
                            onClicked:bridge.openWorkshopItem(itemId)
                            HoverHint { skin:hub.ui; hovered:originalCard.hovered; label:originalCard.Accessible.name } }
                        Btn { objectName:"hubLookup"; Layout.preferredWidth:parent.width<440?134:154; text:ui.t("Сверить связь"); symbol:"link"
                            enabled:!s.hubSearching && !s.busy && !hub.selected.excluded; onClicked:hub.openDetails("") }
                        Btn { symbol:"refresh"; Layout.preferredWidth:parent.width<440?134:154; text:ui.t("Поиск в Steam"); enabled:!s.hubSearching && !!hub.selected.search_url; onClicked:bridge.findPatches([hub.selected.id]) }
                        Item { Layout.fillWidth:true }
                    }
                    ListView {
                        id:matches
                        Layout.fillWidth:true; Layout.fillHeight:true; clip:true; spacing:6
                        model:hub.selected.matches||[]
                        ScrollBar.vertical:ScrollBar {}
                        delegate: Rectangle {
                            id:match; required property var modelData
                            height:modelData.installed?126:102; width:ListView.view.width; radius:8; color:ui.ghost; border.color:selection.subscribed(modelData)?ui.green:modelData.own?"#b68b35":"transparent"
                            Label { x:10; y:8; width:parent.width-22; text:(selection.subscribed(match.modelData)?"✓  ":"")+match.modelData.mod_name; color:selection.subscribed(match.modelData)?ui.green:match.modelData.own?ui.amber:ui.ink; font.weight:Font.DemiBold }
                            Label { x:10; y:32; width:parent.width-20; color:match.modelData.conflict?ui.red:ui.muted
                                text:selection.detail(match.modelData) }
                            Label {
                                objectName:"patchHubCoverage_"+match.modelData.mod_id; visible:!!match.modelData.installed
                                x:10; y:56; width:parent.width-20; color:ui.blue; font.pixelSize:13
                                text:ui.t("Строк в патче")+"   "+ui.num(match.modelData.patch)+"        "+
                                     (width>=420 && match.modelData.eligible?ui.t("Покрытие оригинала")+"   ":"")+
                                     ui.patchCoverage(match.modelData.usable,match.modelData.eligible)
                            }
                            RowLayout {
                                x:10; y:parent.height-44; width:parent.width-20; height:34; spacing:6
                                Btn { objectName:"hubCard_"+match.modelData.mod_id; visible:!!match.modelData.installed
                                    text:ui.t("Открыть карточку"); enabled:!s.hubSearching && !s.busy
                                    Layout.preferredHeight:34; Layout.preferredWidth:parent.width<420?138:148
                                    onClicked:hub.openDetails(match.modelData.mod_id) }
                                WorkshopLink { id:candidateLink; ui:hub.ui; itemId:match.modelData.mod_id
                                    objectName:"hubCandidate_"+itemId; Layout.preferredHeight:34
                                    Layout.preferredWidth:parent.width>532?228:112 }
                                WorkshopButton { ui:hub.ui; installed:selection.subscribed(match.modelData); itemId:match.modelData.mod_id; Layout.preferredWidth:parent.width<420?124:134
                                    Layout.preferredHeight:34; visible:candidateLink.visible && !match.modelData.conflict }
                                Item { Layout.fillWidth:true }
                            }
                        }
                        Label { visible:!parent.count; anchors.centerIn:parent; color:ui.muted; width:parent.width; horizontalAlignment:Text.AlignHCenter; wrapMode:Text.WordWrap
                            text:hub.selected.search_url && !hub.selected.checked && !hub.selected.warning && s.hubCurrent!==hub.selected.id?ui.t("Поиск отправит в Steam название мода."):hub.status(hub.selected) }
                    }
                }
            }
        }
        Loader {
            active: hub.mine; visible: active
            Layout.fillHeight: true; Layout.fillWidth: true; Layout.minimumHeight: 220
            sourceComponent: MyPatches { ui: hub.ui }
        }
        Label { visible: !hub.mine; Layout.fillWidth:true; color:ui.muted; font.pixelSize:13
            text:s.hubSearching?s.hubNotice:hub.notice||s.hubNotice||ui.t("Результаты сохраняются после закрытия. В меню «Обновить» можно сверить даты или запустить новый поиск.") }
    }
}
