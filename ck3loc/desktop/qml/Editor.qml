import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: view
    required property var ui
    property var s: ui.s
    property var current: s.current
    property var labels: ["Все","Переведено","Осталось","Нет перевода","Устарело","Заглушки","Сторонние","Ошибки","Технические"]
    property var codes: ["all","translated","remaining","missing","stale","placeholder","external","errors","technical"]
    property var tabs: ["Обзор","Строки","Изменения","Диагностика","Обмен","Настройки"]
    property var widths: [0.192,0.223,0.233,0.124,0.117,0.111]
    property var reviewKeys: ["","machine","reviewed","approved","unchanged"]
    property bool resetting: false
    function clearFields() {
        resetting=true
        query.clear(); files.currentIndex=0; origin.currentIndex=0; review.currentIndex=0
        resetting=false
    }
    function refine() {
        if (!resetting) bridge.refine(query.text,files.currentIndex>0?files.currentText:"",
            origin.currentIndex>0?s.origins[origin.currentIndex-1]:"",reviewKeys[Math.max(0,review.currentIndex)])
    }
    function focusSearch() { query.forceActiveFocus(); query.selectAll() }
    property string project: s.active
    onProjectChanged: if(query) { delay.stop(); clearFields() }
    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 13; color: ui.ink; elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter; textFormat: Text.PlainText
    }
    component Btn: ControlButton { ui: view.ui; height: 36 }
    component Panel: Rectangle { radius: 12; color: ui.panel; border.color: ui.borderColor }
    component Field: Choice { skin: view.ui;
        id: field; height: 38; font.family: "Segoe UI"; font.pixelSize: 13
        background: Rectangle { radius: 7; color: ui.panel; border.color: field.activeFocus?ui.accent:ui.borderColor }
        contentItem: Txt { leftPadding: 8; text: field.currentText }
        onActivated: view.refine()
    }
    Rectangle {
        width: parent.width; height: 48; color: ui.strip
        Btn { objectName:"editorBack"; x: 6; y: 7; width: 126; height: 34
            text: "←    "+ui.t(s.patchReturn?"Назад":"Библиотека"); onClicked: bridge.back() }
        Segments { skin: ui; x: 146; y: 11; width: Math.max(0,parent.width-966); height: 26; values: s.segments }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 8; y: 7; spacing: 2
            Repeater {
                model: 6
                Btn {
                    required property int index
                    width: [86,130,130,145,95,126][index]; height: 34
                    flat: true; chosen: s.tab===index
                    text: ui.t(view.tabs[index])+(index===1 ? " ("+ui.num(s.stats.all)+")" : index===3 ? " ("+ui.num(s.issueCount)+")":"")
                    symbol: ["overview","lines","changes","diagnostics","exchange","settings"][index]
                    onClicked: bridge.tab(index)
                }
            }
            Btn { objectName:"projectMore"; flat: true; text: "•••"; width: 38; onClicked: more.toggleMenu()
                SurfaceMenu { skin: ui;
                    id: more; y: parent.height
                    SurfaceAction { skin: ui; text: ui.t("История действий"); onTriggered: ui.cmd("history") }
                    SurfaceAction { skin: ui; text: ui.t("Сверить файлы перевода"); onTriggered: ui.cmd("verify") }
                    SurfaceAction { skin: ui; text: ui.t("Записать в игру"); onTriggered: ui.cmd("write") }
                    SurfaceAction { skin: ui; text: ui.t("Убрать перевод сервисов"); onTriggered: ui.cmd("remove") }
                    SurfaceAction { skin: ui; text: ui.t("Дополнительно"); onTriggered: ui.cmd("advanced") }
                }
            }
        }
        Rectangle { y: 47; width: parent.width; height: 1; color: ui.borderColor }
    }
    Item {
        readonly property bool compactLines: s.tab===1 && parent.height<600
        x: 16; y: compactLines?52:64; width: parent.width-32; height: parent.height-y-16
        Txt { visible: s.tab===1; x: 2; y: 2; height: 32; width: parent.width-380; font.pixelSize: 24; font.bold: true; text: ui.t(view.tabs[s.tab]) }
        Txt { visible: s.tab===1; x: 2; y: 40; height: 18; width: parent.width-380; color: ui.muted; font.pixelSize: 14
            text: ui.keyCount(s.stats.all)+"   /   "+ui.num(s.stats.translated)+" "+ui.t("переведено")+"   /   "+ui.num(s.stats.remaining)+" "+ui.t("осталось") }
        Row {
            visible: s.tab===1; anchors.right: parent.right; spacing: 10; y: 9
            Btn { objectName: "clearMarked"; visible: s.markedCount>0; width: 185; height: 39
                text: ui.t("Снять выделение")+" ("+ui.num(s.markedCount)+")"; onClicked: bridge.clearMarked() }
            Btn { width: 132; height: 39; text: ui.t("Экспорт…"); symbol: "export"; onClicked: ui.cmd("export") }
            Btn { objectName: "translateMarked"; width: 210; height: 39; primary: true; symbol: "translate"
                enabled: !s.busy && (s.markedCount>0 || (!!view.current && view.current.category!=="technical"))
                text: ui.t("Перевести выбранное"); onClicked: ui.cmd("selected") }
        }
        SplitView {
            id: split; y: parent.compactLines?64:78; height: parent.height-y; width: parent.width; orientation: Qt.Vertical; visible: s.tab===1
            handle: Rectangle { implicitHeight: 16; color: SplitHandle.hovered ? ui.active : "transparent" }
            Panel {
                id: grid
                SplitView.fillHeight: true; SplitView.minimumHeight: 212
                property int inset: height<335?10:22
                property bool small: height<300
                Row {
                    x: grid.inset; y: grid.small?8:15; width: parent.width-2*x; spacing: 14
                    Column {
                        width: (parent.width-42)*0.396; spacing: 5
                        Txt { visible: !grid.small; height: 17; text: ui.t("Ключ, исходник или перевод"); color: ui.muted }
                        TextField {
                            id: query; objectName: "lineSearch"; width: parent.width; height: 38; leftPadding: 14; rightPadding: 36; placeholderText: ui.t("Поиск по тексту")
                            Btn { x: parent.width-35; width: 32; visible: query.length>0; flat: true; text: "×"; size: 19
                                  onClicked: { delay.stop(); query.clear(); view.refine(); query.forceActiveFocus() } }
                            color: ui.ink; placeholderTextColor: ui.muted; font.family: "Segoe UI"; font.pixelSize: 14
                            background: Rectangle { color: ui.panel; radius: 7; border.color: query.activeFocus?ui.accent:ui.borderColor }
                            onTextEdited: delay.restart()
                            Timer { id: delay; interval: 90; onTriggered: view.refine() }
                        }
                    }
                    Column {
                        width: (parent.width-42)*0.19; spacing: 5
                        Txt { visible: !grid.small; height: 17; text: ui.t("Файл"); color: ui.muted }
                        Field { id: files; width: parent.width; model: [ui.t("Все файлы")].concat(s.files) }
                    }
                    Column {
                        width: (parent.width-42)*0.195; spacing: 5
                        Txt { visible: !grid.small; height: 17; text: ui.t("Происхождение"); color: ui.muted }
                        Field { id: origin; width: parent.width; model: [ui.t("Все источники")].concat(s.originLabels) }
                    }
                    Column {
                        width: (parent.width-42)*0.219; spacing: 5
                        Txt { visible: !grid.small; height: 17; text: ui.t("Проверка"); color: ui.muted }
                        Field { id: review; width: parent.width; model: [ui.t("Все статусы"),ui.t("Не проверено"),ui.t("Проверено"),ui.t("Утверждено"),ui.t("Совпадает с оригиналом")] }
                    }
                }
                Flickable {
                    id: groups; x: grid.inset; y: grid.small?53:92; width: parent.width-2*x; height: 32; clip: true; contentWidth: pills.width
                    Row {
                        id: pills; spacing: 7
                        Repeater {
                            model: 9
                            Btn {
                                required property int index
                                property string code: view.codes[index]
                                width: visible ? [118,170,165,155,140,159,120,125,133][index] : 0
                                visible: index<8 || s.stats[code]>0
                                height: 32; flat: true; size: 12; chosen: s.group===code
                                text: ui.t(view.labels[index])+" ("+ui.num(s.stats[code])+")"
                                background: Rectangle { radius: 7; color: parent.chosen||parent.hovered?ui.active:ui.ghost }
                                onClicked: bridge.filterLines(code)
                            }
                        }
                    }
                }
                Rectangle {
                    id: header; x: grid.inset; y: groups.y+groups.height+(grid.small?6:19); width: parent.width-x*2
                    height: grid.small?26:34; radius: 6; color: ui.ghost
                    Row {
                        anchors.fill: parent
                        Repeater {
                            model: 6
                            Txt {
                                required property int index
                                leftPadding: index===0?36:12; width: parent.width*view.widths[index]; height: parent.height; font.pixelSize: 12
                                color: ui.muted; font.weight: Font.DemiBold
                                text: ui.t(["Ключ","Исходник","Перевод","Состояние","Источник","Проверка"][index])+
                                      (index===1?"    "+s.source.slice(0,2).toUpperCase():index===2?"    "+s.target.slice(0,2).toUpperCase():"")
                            }
                        }
                    }
                }
                ListView {
                    id: lines; x: grid.inset; y: header.y+header.height; width: header.width; height: parent.height-y-35
                    objectName: "lineListView"
                    clip: true; model: lineList; reuseItems: true; boundsBehavior: Flickable.StopAtBounds
                    property int selectedRow: s.lineIndex
                    onSelectedRowChanged: {
                        if (selectedRow>=0 && selectedRow<count) {
                            currentIndex=selectedRow
                            positionViewAtIndex(selectedRow,ListView.Contain)
                        }
                    }
                    ScrollBar.vertical: ScrollBar {}
                    Keys.onReturnPressed: if (currentItem) bridge.selectLineAt(currentIndex)
                    Keys.onSpacePressed: if (currentItem) bridge.toggleLine(currentIndex)
                    Keys.onPressed: event => {
                        if (!count) return
                        let step=Math.max(1,Math.floor(height/(grid.small?30:44))-1)
                        let index=selectedRow
                        switch (event.key) {
                            case Qt.Key_Home: index=0; break
                            case Qt.Key_End: index=count-1; break
                            case Qt.Key_Down: index++; break
                            case Qt.Key_Up: index--; break
                            case Qt.Key_PageUp: index-=step; break
                            case Qt.Key_PageDown: index+=step; break
                            default: return
                        }
                        bridge.selectLineAt(Math.min(count-1,Math.max(0,index)))
                        event.accepted=true
                    }
                    delegate: Rectangle {
                        id: entry
                        required property var lineInfo
                        readonly property var modelData: lineInfo
                        required property int index
                        width: lines.width; height: grid.small?30:44
                        color: view.current && view.current.key===modelData.key ? ui.active : hot.hovered ? ui.ghost : ui.panel
                        HoverHandler { id: hot }
                        Row {
                            anchors.fill: parent
                            Repeater {
                                model: 6
                                Txt {
                                    required property int index
                                    property var r: entry.modelData
                                    leftPadding: index===0?36:12; rightPadding: 5; width: parent.width*view.widths[index]; height: parent.height
                                    font.weight: index===0?Font.DemiBold:Font.Normal
                                    color: index===0?ui.ink:index===3 && r.category==="translated"?ui.green:index===3 && r.category==="stale"?ui.amber:ui.muted
                                    text: [r.key,r.text,r.target||"—",r.status,r.method==="mcp"?"LLM / MCP":r.provider==="external_llm" && r.method==="file"?"LLM / "+ui.t("Файл"):r.provider?ui.providerTitle(r.provider):r.origin,r.target?r.review:"—"][index]
                                }
                            }
                        }
                        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: ui.borderColor }
                        MouseArea { anchors.fill: parent; onClicked: { lines.forceActiveFocus(); bridge.selectLineAt(entry.index) } }
                        CheckBox {
                            id: mark
                            objectName: "markLine_"+entry.lineInfo.key
                            Accessible.name: entry.lineInfo.key
                            width: 34; height: parent.height
                            visible: entry.lineInfo.category!=="technical"
                            enabled: !s.busy
                            checked: entry.lineInfo.marked
                            nextCheckState: function() { return checkState }
                            onClicked: bridge.toggleLine(entry.index)
                            indicator: Rectangle {
                                anchors.centerIn: parent; width: 17; height: 17; radius: 4
                                color: mark.checked?ui.accent:ui.panel
                                border.color: mark.visualFocus||mark.hovered||mark.checked?ui.accent:ui.muted
                                Txt { anchors.centerIn: parent; color: "white"; text: "✓"; visible: mark.checked }
                            }
                        }
                    }
                    Txt { visible: !lines.count; anchors.centerIn: parent; color: ui.muted; text: ui.t("Нет совпадений") }
                }
                Txt { x: grid.inset; y: parent.height-35; height: 34; color: ui.muted
                    text: (s.lineIndex>=0 ? ui.num(s.lineIndex+1)+" "+ui.t("из") : ui.t("Всего строк"))+"  "+ui.num(s.count) }
                Txt { anchors.right: parent.right; anchors.rightMargin: grid.inset; y: parent.height-35; height: 34
                    color: translation.codesUnlocked?ui.amber:ui.muted
                    text: ui.t(translation.codesUnlocked?"Игровые коды открыты. Ctrl + клик для защиты":"Игровые коды защищены. Ctrl + клик в переводе для правки") }
            }
            Panel {
                id: editor; objectName: "editor"; SplitView.preferredHeight: Math.min(380,split.height*0.42)
                SplitView.minimumHeight: 135; clip: true
                property bool small: height<285
                property string problem: ""
                property bool editable: !!view.current && !s.busy
                Txt { x: 22; y: smallY(); function smallY(){return editor.small?3:16}
                    width: parent.width/2; height: 24; font.pixelSize: 17; font.weight: Font.DemiBold
                    text: view.current ? view.current.key : ui.t("Выберите строку") }
                Txt { visible: !editor.small; x: parent.width/2; y: 17; width: parent.width/2-22; height: 22; horizontalAlignment: Text.AlignRight
                    color: ui.muted; text: view.current ? view.current.file+":"+view.current.line : "" }
                Row {
                    id: fields; x: 22; y: editor.small?30:69; width: parent.width-44; height: parent.height-y-(editor.small?55:153); spacing: 14
                    Column {
                        width: (parent.width-14)/2; spacing: 10
                        Txt { visible: !editor.small; height: 20; text: ui.t("Исходник")+"    "+ui.languageTitle(s.source); color: ui.muted; font.weight: Font.DemiBold }
                        ScrollView {
                            width: parent.width; height: fields.height-(editor.small?0:30)
                            TextArea {
                                readOnly: true; selectByMouse: true; text: view.current ? view.current.text : ""
                                color: ui.ink; font.family: "Segoe UI"; font.pixelSize: 16; padding: 14; wrapMode: TextEdit.Wrap
                                background: Rectangle { radius: 8; color: ui.ghost; border.color: ui.borderColor }
                            }
                        }
                    }
                    Column {
                        width: (parent.width-14)/2; spacing: 10
                        Txt { visible: !editor.small; height: 20; text: ui.t("Перевод")+"    "+ui.languageTitle(s.target); color: ui.muted; font.weight: Font.DemiBold }
                        ScrollView {
                            width: parent.width; height: fields.height-(editor.small?0:30)
                            TextArea {
                                id: translation; objectName: "translation"; readOnly: !editor.editable; selectByMouse: true
                                color: ui.ink; font.family: "Segoe UI"; font.pixelSize: 16; padding: 14; wrapMode: TextEdit.Wrap
                                background: Rectangle { radius: 8; color: ui.panel; border.color: editor.problem?ui.red:ui.accent }
                                property bool codesUnlocked: false
                                property string acceptedText: ""
                                property string activeKey: ""
                                textFormat: TextEdit.PlainText
                                TapHandler {
                                    acceptedModifiers: Qt.ControlModifier
                                    enabled: editor.editable
                                    onTapped: translation.codesUnlocked=!translation.codesUnlocked
                                }
                                onTextChanged: {
                                    if (!view.current) return
                                    if (!codesUnlocked && text!==acceptedText && text!==view.current.text
                                            && !bridge.codesMatch(acceptedText,text)) {
                                        let pos=cursorPosition
                                        text=acceptedText
                                        cursorPosition=Math.min(pos,length)
                                        return
                                    }
                                    acceptedText=text
                                    editor.problem=bridge.draft(text)
                                }
                                Keys.onPressed: event => {
                                    if(event.key===Qt.Key_Return && event.modifiers & Qt.ControlModifier) {
                                        if (save.enabled) save.clicked()
                                        event.accepted=true
                                    }
                                }
                            }
                        }
                    }
                }
                Connections {
                    target: view
                    function onCurrentChanged() {
                        let value=view.current?view.current.draft:""
                        let key=view.current?view.current.key:""
                        if (key!==translation.activeKey) translation.codesUnlocked=false
                        translation.activeKey=key
                        translation.acceptedText=value
                        if (translation.text!==value) translation.text=value
                        editor.problem=view.current?bridge.draft(value):""
                    }
                }
                Txt { visible: !editor.small; x: 22; y: parent.height-136; height: 25; width: parent.width/2-30; color: ui.amber
                    text: view.current && view.current.previous && view.current.previous!==view.current.text ? ui.t("Прежний текст")+"   "+view.current.previous : "" }
                Txt { x: editor.small?22:parent.width/2+7; y: parent.height-(editor.small?56:136); width: parent.width/2-30; height: 21
                    color: editor.problem?ui.red:ui.muted
                    text: editor.problem || (!editor.small && view.current ? [view.current.origin,view.current.method==="mcp"?"MCP":"",view.current.model,view.current.review].filter(Boolean).join("     ") : "") }
                Rectangle { visible: !editor.small; x: 22; width: parent.width-44; height: 1; y: parent.height-93; color: ui.borderColor }
                Row {
                    x: 22; y: parent.height-(editor.small?42:67); spacing: 10
                    Btn { width: 173; symbol: "changes"; text: ui.t("История строки"); onClicked: ui.cmd("history") }
                    Btn { width: 174; text: ui.t("Вставить оригинал"); enabled: editor.editable; onClicked: translation.text=view.current.text }
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 22; y: parent.height-(editor.small?42:67); spacing: 10
                    Btn { width: 222; text: ui.t("Утвердить"); enabled: save.enabled; onClicked: bridge.saveLine(translation.text,"approved") }
                    Btn { id: save; objectName: "saveEdit"; width: 194; primary: true; text: ui.t("Сохранить правку"); enabled: editor.editable && !editor.problem && !!translation.text.trim()
                        onClicked: bridge.saveLine(translation.text,"reviewed") }
                }
            }
        }
        ProjectTabs { anchors.fill: parent; visible: s.tab!==1; ui: view.ui }
    }
}
