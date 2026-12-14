import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Item {
    id: tabs
    required property var ui
    property var s: ui.s
    property var info: s.info || {}
    property var changes: info.changes || []
    property var history: info.history || []
    property var exportsList: info.exports || []
    property var selected: ({})
    property string marker: s.game+" "+s.active+" "+(info.revision||"")
    property string mode: "inherit"
    property string changeFilter: ""
    property var titles: ["","Строки","Изменения","Диагностика","Обмен","Настройки проекта"]
    property var kinds: ({added:"Новый",removed:"Удалён",moved:"Перемещён",changed:"Изменён"})
    property int lastTab: s.tab
    onLastTabChanged: selected=({})
    onMarkerChanged: {
        selected=({})
        if (!info.revision || !guidance) return
        mode=info.mode
        guidance.text=info.guidance||""
        destination.currentIndex=info.write_mode==="patch_mod"?1:0
        build.currentIndex=["auto","full","delta"].indexOf(info.build_mode)
    }
    Popup {
        id:repairs; width:Math.min(tabs.width-24,720); height:Math.min(tabs.height-24,510)
        anchors.centerIn:Overlay.overlay; padding:20; modal:true; focus:true
        background:Rectangle { color:ui.panel; border.color:ui.borderColor; radius:12 }
        contentItem:ColumnLayout {
            Heading { text:ui.t("Исправление регистра переменных") }
            Txt { Layout.fillWidth:true; wrapMode:Text.Wrap; color:ui.muted
                text:ui.t("Изменения попадут в проект. Запись игровых файлов выполняется отдельно.") }
            ListView {
                Layout.fillWidth:true; Layout.fillHeight:true; clip:true; model:s.repairRows||[]
                delegate:Column {
                    required property var modelData
                    width:ListView.view.width-16; spacing:6
                    Txt { width:parent.width; color:ui.blue; text:modelData.key }
                    Txt { width:parent.width; text:modelData.before; wrapMode:Text.Wrap }
                    Txt { width:parent.width; text:modelData.after; color:ui.green; wrapMode:Text.Wrap }
                    Item { height:14 }
                }
                ScrollBar.vertical:ScrollBar {}
            }
            RowLayout {
                Btn { text:ui.t("Отмена"); onClicked:repairs.close() }
                Btn { objectName:"repairConfirm"; primary:true; text:ui.t("Исправить в проекте")
                    onClicked:{ repairs.close(); bridge.repairDiagnostics() } }
            }
        }
    }
    function openKey(key) {
        ui.filter("all")
        bridge.jump(key)
    }
    component Txt: Text {
        font.family: "Segoe UI"; font.pixelSize: 13; color: ui.ink; elide: Text.ElideRight
        verticalAlignment: Text.AlignVCenter; textFormat: Text.PlainText
    }
    component Heading: Txt { font.pixelSize: 17; font.weight: Font.DemiBold }
    component Btn: ControlButton {
        ui: tabs.ui; implicitHeight: 38; implicitWidth: 174
    }
    component Panel: Rectangle { radius: 12; color: ui.panel; border.color: ui.borderColor }
    component Pair: Row {
        required property string label
        required property string value
        height: 24
        readonly property real labelWidth: Math.max(100, width*0.44)
        Txt { height: parent.height; width: parent.labelWidth-6; text: ui.t(parent.label); color: ui.muted
            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 10 }
        spacing: 6
        Txt { height: parent.height; width: parent.width-parent.labelWidth; text: parent.value||"—" }
    }
    component Block: Column {
        id: block
        required property string label
        required property string value
        spacing: 10
        Txt { width: parent.width; text: ui.t(parent.label); color: ui.muted }
        Rectangle {
            height: 95; width: parent.width; color: ui.ghost; radius: 8
            ScrollView {
                anchors.fill: parent; anchors.margins: 10
                TextArea { readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; font.pixelSize: 14; color: ui.ink
                           text: block.value; background: null }

            }
        }
    }
    ScrollView {
        id: overview; objectName: "overview"; visible: s.tab===0; anchors.fill: parent; clip: true
        contentWidth: availableWidth; contentHeight: Math.max(994,height)
        Column {
            width: overview.availableWidth; spacing: 14
            Row {
                width: parent.width; spacing: 14
                Rectangle {
                    objectName: "cover"; width: Math.min(432,parent.width*0.32); height: 243; radius: 13; color: "#29333a"; clip: true
                    Heading { visible: !s.cover; anchors.centerIn: parent; color: "white"; width: parent.width-40; horizontalAlignment: Text.AlignHCenter; text: s.name }
                    Image { anchors.fill: parent; source: s.cover || ""; fillMode: Image.PreserveAspectCrop; cache: false; mipmap: true; smooth: true }
                }
                Panel {
                    width: parent.width-parent.children[0].width-14; height: 243
                    RowLayout {
                        x: 20; y: 12; width: parent.width-40; height: 33; spacing: 16
                        Heading { text: s.name; font.pixelSize: 22; Layout.maximumWidth: parent.width*0.56 }
                        Txt { text: info.type==="Local" ? ui.t("Локальный") : info.type||""; color: ui.blue }
                        Txt { text: s.active; color: ui.muted; Layout.fillWidth: true }
                        Btn {
                            id: pairButton; objectName: "pairButton"; Layout.preferredWidth: 122; Layout.preferredHeight: 32
                            text: ui.languageTitle(s.source)+" → "+ui.languageTitle(s.target)
                            Impl.IconImage { anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
                                width: 16; height: 16; color: ui.muted; source: ui.ico("down"); rotation: languages.visible ? 180 : 0 }
                            onClicked: languages.visible=!languages.visible
                            Popup {
                                id: languages; objectName: "languagePopup"; y: pairButton.height+5; x: pairButton.width-width
                                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                                width: 350; height: 126; padding: 14; focus: true
                                background: Panel { objectName:"languageSurface" }
                                onAboutToShow: {
                                    fromLang.currentIndex=preferences.data.codes.indexOf(s.source)
                                    toLang.currentIndex=preferences.data.codes.indexOf(s.target)
                                }
                                contentItem: Column {
                                    spacing: 6
                                    Row {
                                        spacing: 10
                                        Column {
                                            Txt { text: ui.t("Оригинал"); height: 22 }
                                            Choice { id: fromLang; skin: tabs.ui; width: 156; model: preferences.data.languages }
                                        }
                                        Column {
                                            Txt { text: ui.t("Перевод"); height: 22 }
                                            Choice { id: toLang; skin: tabs.ui; width: 156; model: preferences.data.languages }
                                        }
                                    }
                                    Btn {
                                        width: parent.width; height: 32; primary: true
                                        text: ui.t("Выбрать для этого мода")
                                        enabled: fromLang.currentIndex!==toLang.currentIndex && !s.busy && !!info.revision
                                        onClicked: {
                                            languages.close()
                                            bridge.changePair(preferences.data.codes[fromLang.currentIndex],preferences.data.codes[toLang.currentIndex])
                                        }
                                    }
                                }
                            }
                        }
                    }
                    Row {
                        x: 20; y: 54; width: parent.width-40
                        Column {
                            width: parent.width*0.36
                            Pair { width: parent.width; label: "Автор"; value: info.author||"—" }
                            Pair { width: parent.width; label: "Версия мода"; value: info.version||"—" }
                            Pair { width: parent.width; label: "Версия игры"; value: info.supported||"—" }
                            Pair { width: parent.width; label: "Зависимости"; value: (info.dependencies||[]).join(", ") }
                        }
                        Column {
                            width: parent.width*0.34
                            Pair { width: parent.width; label: "Оригинал"; value: ui.languageTitle(s.source)+"   "+ui.num(s.stats.all) }
                            Pair { width: parent.width; label: "Перевод"; value: ui.languageTitle(s.target)+"   "+ui.num(s.stats.translated) }
                            Pair { width: parent.width; label: "Заглушки"; value: ui.num(s.stats.placeholder) }
                            Pair { width: parent.width; label: "Осталось"; value: ui.num(s.stats.remaining) }
                        }
                        Column {
                            width: parent.width*0.30
                            Pair { width: parent.width; label: "Файлы"; value: ui.num(s.fileCount) }
                            Pair { width: parent.width; label: "Собственные"; value: ui.num(info.files) }
                            Pair { width: parent.width; label: "Сообщения"; value: ui.num(s.issueCount) }
                            Pair { width: parent.width; label: "Задания"; value: ui.num((info.jobs||[]).length) }
                        }
                    }
                    Rectangle {
                        x: 20; y: 155; width: parent.width-40; height: 43; color: ui.ghost; radius: 7
                        ScrollView {
                            anchors.fill: parent
                            TextArea { text: info.description||ui.t("Нет описания"); readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; color: ui.muted; background: null }
                        }
                    }
                    Btn { x: parent.width-226; y: 201; symbol: "copy"; flat: true; width: 36; Accessible.name: ui.t("Копировать путь"); onClicked: { modPath.selectAll(); modPath.copy(); modPath.deselect() } }
                    TextField { id: modPath; x: 20; y: 203; height: 33; width: parent.width-252; text: s.path; readOnly: true; selectByMouse: true; color: ui.ink; background: null }
                    Btn { x: parent.width-186; y: 201; text: ui.t("Открыть папку мода"); flat: true; onClicked: ui.cmd("openFolder") }
                }
            }
            Panel {
                width: parent.width; height: 76
                RowLayout {
                    anchors.fill: parent; anchors.margins: 20; spacing: 18
                    Impl.IconImage { color: ui.blue; source: ui.ico("link"); width: 18; height: 18 }
                    Heading { visible: !s.linkedTitle; text: ui.t("Связанный перевод не выбран"); font.pixelSize: 15; Layout.fillWidth: true }
                    Btn { objectName:"linkedTitle"; visible: !!s.linkedTitle; flat:true; text:s.linkedTitle||""; Layout.fillWidth:true; onClicked:bridge.showLinked(s.active) }
                    Btn { visible: !!info.linked && tabs.width>1050; text: ui.t("Сравнить"); onClicked: bridge.comparePatch(info.linked,0) }
                    Txt { text: ui.num(s.stats.external)+"   "+ui.t("Сторонние"); color: ui.muted }
                    Btn { text: ui.t("Показать строки"); onClicked: ui.filter("external") }
                    Btn { text: ui.t("Выбрать перевод"); onClicked: ui.cmd("lookup") }
                }
            }
            Panel {
                width: parent.width; height: 250
                Heading { x: 20; y: 17; text: ui.t("Перевод") }
                Rectangle {
                    x: 115; y: 15; width: 112; height: 24; radius: 6; color: ui.dark?"#17372f":"#e7f5ee"
                    Txt { anchors.centerIn: parent; color: ui.green; text: s.stats.eligible?ui.coverage(s.stats.translated,s.stats.eligible)+" "+ui.t("готово"):"—" }
                }
                Segments { id: segmentPalette; visible: false; skin: tabs.ui; values: s.segments }
                Row {
                    objectName: "coverageLegend"; x: 20; y: 52; height: 23; spacing: 22
                    width: parent.width-248; clip: true
                    Repeater {
                        model: Object.keys(segmentPalette.paletteMap).filter(k=>s.segments[k]>0)
                        Row {
                            required property string modelData
                            spacing: 9
                            Rectangle { anchors.verticalCenter: parent.verticalCenter; height: 10; width: 10; radius: 3; color: segmentPalette.paletteMap[parent.modelData] }
                            Txt { text: ui.sourceNames[parent.modelData]+"   "+ui.num(s.segments[parent.modelData]) }
                        }
                    }
                }
                Txt { anchors.right: parent.right; anchors.rightMargin: 20; y: 52; color: ui.muted
                      text: ui.t("Переведено")+"   "+ui.num(s.stats.translated)+" / "+ui.num(s.stats.eligible) }
                Rectangle { x: 20; y: 84; height: 1; width: parent.width-40; color: ui.borderColor }
                Row {
                    x: 20; y: 100; spacing: 10
                    Btn { text: ui.t("Быстрый перевод"); primary: true; symbol: "translate"; onClicked: ui.cmd("translate") }
                    Btn { text: ui.t("Расширенный перевод"); symbol: "settings"; width: 212; onClicked: ui.cmd("advanced") }
                    Btn { text: ui.t("Экспорт задания…"); symbol: "export"; onClicked: ui.cmd("export") }
                    Btn { text: ui.t("Импорт результата…"); symbol: "exchange"; width: 193; onClicked: ui.cmd("import") }
                }
                Row {
                    visible: parent.width>1180; anchors.right: parent.right; anchors.rightMargin: 20; y: 99; spacing: 20
                    Rectangle {
                        width: 144; height: 23; radius: 6; color: ui.active
                        Txt { anchors.centerIn: parent; color: ui.blue; text: ui.providerTitle(s.provider); width: parent.width-10; horizontalAlignment: Text.AlignHCenter }
                    }
                    Txt { text: ui.t("К переводу")+"  "+ui.keyCount(s.stats.remaining); font.weight: Font.DemiBold }
                }
                Txt { visible: parent.width>1050; anchors.right: parent.right; anchors.rightMargin: 20; y: 126; color: ui.muted; text: ui.t("Перед запуском откроется план перевода") }
                Rectangle { x: 20; y: 156; height: 1; width: parent.width-40; color: ui.borderColor }
                RowLayout {
                    x: 20; y: 170; width: parent.width-40; height: 65; spacing: 16
                    Column {
                        spacing: 4
                        Txt { text: ui.t("Куда сохранить"); color: ui.muted }
                        WriteChoice { objectName: "writeDestination"; ui: tabs.ui; width: 195 }
                    }
                    Column {
                        Layout.fillWidth: true; spacing: 4
                        Txt { text: ui.t("Папка результата по умолчанию"); color: ui.muted; width: parent.width }
                        Row {
                            width: parent.width
                            Txt {
                                width: parent.width-40; text: s.outputPath||"—"; elide: Text.ElideLeft; height: 38
                                HoverHandler { id: pathHover }
                                HoverHint { skin: tabs.ui; hovered: pathHover.hovered; label: s.outputPath||"" }
                            }
                            Btn {
                                objectName: "copyOutputPath"; symbol: "copy"; width: 38; flat: true; enabled: !!s.outputPath
                                Accessible.name: ui.t("Копировать путь")
                                onClicked: { output.selectAll(); output.copy(); output.deselect() }
                                TextEdit { id: output; visible: false; text: s.outputPath||"" }
                            }
                        }
                    }
                    Btn { text: ui.t("Сверить файлы"); symbol: "full"; onClicked: ui.cmd("verify") }
                    Btn { text: ui.t("Записать в игру"); symbol: "folder"; onClicked: ui.cmd("write") }
                }
            }
            Panel {
                width: parent.width; height: 88
                Rectangle {
                    x: 20; y: 23; width: 42; height: 42; radius: 11; color: ui.ghost
                    Impl.IconImage { color: ui.blue; anchors.centerIn: parent; source: ui.ico("export"); width: 19; height: 19 }
                }
                Heading { x: 80; y: 18; text: ui.t("Публикация русификатора") }
                Txt { x: 80; y: 50; width: parent.width-355; text: ui.t("Для публикации в Workshop подготовьте перевод, обложку и описание."); color: ui.muted }
                Btn { objectName: "preparePublication"; x: parent.width-254; width: 234; y: 25; symbol: "export"
                      enabled: !s.busy && !!info.revision; text: ui.t("Подготовить публикацию…"); onClicked: ui.cmd("publication") }
            }
            Panel {
                width: parent.width; height: Math.max(281,overview.height-713)
                Heading { x: 20; y: 19; text: ui.t("Журнал действий") }
                Btn { x: parent.width-195; y: 10; flat: true; text: ui.t("Вся история")+"   ›"; onClicked: ui.cmd("history") }
                ListView {
                    x: 20; y: 55; width: parent.width-40; height: parent.height-y-16; clip: true
                    model: tabs.history.concat(info.jobs||[])
                    delegate: Txt {
                        required property var modelData
                        width: ListView.view.width; height: 38; color: ui.muted
                        text: ui.formatStamp(modelData.created_at)+"          "+ui.historyLabel(modelData.kind||modelData.state)+"          "+(modelData.provider?ui.providerTitle(modelData.provider):"")+"      "+(modelData.undone?ui.t("Отменено"):"")
                    }
                    Txt { visible: parent.count===0; text: ui.t("Нет действий"); color: ui.muted }
                    ScrollBar.vertical: ScrollBar {}
                }
            }
        }
    }
    Txt { visible: s.tab>1; y: 2; text: ui.t(titles[s.tab]); font.pixelSize: 24; font.bold: true }
    Txt { visible: s.tab>1; y: 40; width: parent.width-410; text: s.name+"    /    "+s.active+"    /    "+ui.languageTitle(s.source)+" → "+ui.languageTitle(s.target); color: ui.muted }
    Row {
        anchors.right: parent.right; y: 9; spacing: 12; visible: s.tab>1
        Btn { text: ui.t(["","","История операций","Сверить файлы","Импортировать файлы…","Вернуться к обзору"][s.tab])
              onClicked: s.tab===5?bridge.tab(0):ui.cmd(["","","history","verify","import"][s.tab]) }
        Btn { primary: true; enabled: !s.busy && !!info.revision
            text: ui.t(["","","Перевести изменения","Проверить снова","Создать задание","Сохранить"][s.tab])
            onClicked: {
                if(s.tab===5)bridge.saveOptions(["in_mod","patch_mod"][destination.currentIndex],["auto","full","delta"][build.currentIndex],mode,guidance.text)
                else if(s.tab===3)bridge.refreshMod(s.active)
                else ui.cmd(s.tab===2?"translate":"export")
            }
        }
    }
    Item {
        objectName: "changes"; visible: s.tab===2; width: parent.width; y: 78; height: parent.height-y
        Panel {
            width: parent.width; height: parent.height*0.60
            Row {
                x: 22; y: 20; width: parent.width-44; spacing: 10
                Repeater {
                    model: ["","added","changed","removed","moved"]
                    Btn { required property string modelData; width: (parent.width-40)/5; height: 64; chosen: tabs.changeFilter===modelData
                        text: ui.t(kinds[modelData]||"Все изменения")+"   "+(modelData?changes.filter(c=>c.kind===modelData).length:changes.length)
                        onClicked: tabs.changeFilter=modelData }
                }
            }
            ListView {
                x: 22; y: 100; width: parent.width-44; height: parent.height-y-20; clip: true
                model: tabs.changeFilter?changes.filter(c=>c.kind===tabs.changeFilter):changes
                delegate: Rectangle {
                    required property var modelData
                    property var entry: modelData
                    height: 46; width: ListView.view.width; color: tabs.selected.key===entry.key?ui.active:ui.panel
                    Row {
                        anchors.fill: parent
                        Txt { width: parent.width*0.14; height: 46; text: ui.t(kinds[entry.kind]); color: entry.kind==="removed"?ui.red:ui.green }
                        Txt { width: parent.width*0.24; height: 46; text: entry.key }
                        Txt { width: parent.width*0.31; height: 46; text: entry.before||"—"; color: ui.muted }
                        Txt { width: parent.width*0.31; height: 46; text: entry.after||"—" }
                    }
                    MouseArea { anchors.fill: parent; onClicked: tabs.selected=parent.entry }
                }
                Txt { visible: !parent.count; text: ui.t("Нет изменений для сравнения"); color: ui.muted }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        Panel {
            width: parent.width; y: parent.height*0.60+16; height: parent.height-y; clip: true
            Heading { x: 22; y: 18; width: parent.width-235; text: tabs.selected.key||ui.t("Выберите строку") }
            Btn { x: parent.width-196; y: 12; text: ui.t("Открыть в строках"); enabled: !!tabs.selected.key && tabs.selected.kind!=="removed"; onClicked: tabs.openKey(tabs.selected.key) }
            Row {
                x: 22; y: 63; spacing: 16; width: parent.width-44
                Block { width: (parent.width-32)/3; label: "Было"; value: tabs.selected.before||"—" }
                Block { width: (parent.width-32)/3; label: "Стало"; value: tabs.selected.after||"—" }
                Block { width: (parent.width-32)/3; label: "Файл"; value: tabs.selected.file||"—" }
            }
        }
    }
    ColumnLayout {
        objectName: "diagnostics"; visible: s.tab===3; width: parent.width; y: 78; height: parent.height-y; spacing: 14
        Panel {
            Layout.fillWidth: true; Layout.preferredHeight: parent.height>550?148:82
            Row {
                x: 16; y: 12; width: parent.width-32; spacing: 10
                component Metric: Btn {
                    required property string group
                    required property string title
                    width: (parent.width-30)/4; height: 58; chosen: s.diagnosticGroup===group
                    text: ui.t(title)+"     "+ui.num(group==="all"?s.stats.all:s.diagnosticCounts[group]||0)
                    onClicked: bridge.diagnose(group,0)
                }
                Metric { title: "Проверено ключей"; group: "all" }
                Metric { objectName: "diagnosticErrors"; title: "Ошибки"; group: "error" }
                Metric { title: "Предупреждения"; group: "warning" }
                Metric { title: "Информация"; group: "info" }
            }
            Rectangle {
                visible: parent.height>90; x: 16; y: 84; width: parent.width-32; height: 48; color: ui.ghost; radius: 8
                Txt { x: 14; height: parent.height; color: s.diagnosticCounts.error?ui.red:ui.green
                    text: ui.t(s.diagnosticCounts.error?"Есть ошибки в строках или файлах":"Критических ошибок нет")+"    "+ui.t("Устарело")+"   "+ui.num(s.stats.stale) }
            }
        }
        Panel {
            Layout.fillWidth: true; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 16; spacing: 8
                RowLayout {
                    Heading { Layout.fillWidth: true; text: ui.t("Результаты проверки")+"    "+ui.num(s.diagnosticTotal) }
                    Btn { objectName:"repairPreview"; visible:!!s.repairCount; enabled:!s.busy
                        text:ui.t("Исправить")+"   "+ui.num(s.repairCount); onClicked:repairs.open() }
                    Btn { Layout.preferredWidth: 42; text: "‹"; enabled: s.diagnosticPage>0; onClicked: bridge.diagnose(s.diagnosticGroup,s.diagnosticPage-1) }
                    Txt { text: (s.diagnosticPage+1)+" / "+Math.max(1,Math.ceil(s.diagnosticTotal/50)) }
                    Btn { Layout.preferredWidth: 42; text: "›"; enabled: (s.diagnosticPage+1)*50<s.diagnosticTotal; onClicked: bridge.diagnose(s.diagnosticGroup,s.diagnosticPage+1) }
                }
                ListView {
                    id: checks; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    model: s.diagnosticRows; ScrollBar.vertical: ScrollBar {}
                    delegate: Rectangle {
                        id: check
                        required property var modelData
                        required property int index
                        height: 54; width: checks.width-12; radius: 6
                        color: checks.currentIndex===index?ui.active:ui.panel
                        MouseArea { anchors.fill: parent; onClicked: checks.currentIndex=check.index }
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 8; spacing: 14
                            Txt { Layout.preferredWidth: parent.width*0.25; text: check.modelData.key||ui.t("Файл"); color: ui.blue }
                            Txt { Layout.fillWidth: true; text: check.modelData.file+"    "+check.modelData.line }
                            Txt { Layout.preferredWidth: parent.width*0.25; text: check.modelData.reason; color: ui.amber }
                            Btn { flat: true; text: ui.t(check.modelData.key?"Открыть строку":"Подробнее")
                                onClicked: { checks.currentIndex=check.index; if(check.modelData.key)bridge.openDiagnostic(check.index) } }
                        }
                    }
                    Txt { anchors.centerIn: parent; visible: !checks.count; text: ui.t("Нет сообщений"); color: ui.muted }
                }
            }
        }
        Panel {
            property var entry: checks.currentItem?checks.currentItem.modelData:({})
            id: selectedIssue; visible: !!checks.count; Layout.fillWidth: true; Layout.preferredHeight: parent.height>550?196:98
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 14
                Heading { Layout.fillWidth: true; text: (selectedIssue.entry.key||"")+"   "+(selectedIssue.entry.reason||"") }
                Txt { Layout.fillWidth: true; text: (selectedIssue.entry.file||"")+"    "+(selectedIssue.entry.line||""); color: ui.blue }
                RowLayout {
                    visible: !!selectedIssue.entry.key && selectedIssue.height>100
                    Block { Layout.fillWidth: true; label: selectedIssue.entry.duplicate?"Текст дубликата":"Оригинал"; value: selectedIssue.entry.text||"" }
                    Block { Layout.fillWidth: true; visible: !selectedIssue.entry.duplicate; label: "Перевод"; value: selectedIssue.entry.target||"" }
                }
            }
        }
    }
    Column {
        objectName: "exchange"; visible: s.tab===4; width: parent.width; y: 78; height: parent.height-y; spacing: 16
        Panel {
            width: parent.width; height: parent.height*0.42
            Heading { x: 22; y: 20; text: ui.t("История комплектов") }
            ListView {
                x: 22; y: 60; width: parent.width-44; height: parent.height-y-14; clip: true; model: tabs.exportsList
                delegate: Btn { required property var modelData; width: ListView.view.width; height: 43
                    text: modelData.export_id+"       "+ui.formatStamp(modelData.created_at)+"      "+modelData.format+"      "+modelData.received+" / "+modelData.unit_count
                    onClicked: tabs.selected=modelData }
                Txt { visible: !parent.count; text: ui.t("Нет выгрузок"); color: ui.muted }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        Panel {
            width: parent.width; height: parent.height*0.58-16
            Heading { x: 22; y: 20; text: tabs.selected.export_id||ui.t("Части выгрузки") }
            ListView {
                x: 22; y: 64; width: parent.width-44; height: parent.height-y-15; clip: true; model: tabs.selected.parts||[]
                delegate: Txt { required property var modelData; width: ListView.view.width; height: 40
                                text: modelData.path+"         "+modelData.received+" / "+modelData.total }
                ScrollBar.vertical: ScrollBar {}
            }
        }
    }
    ScrollView {
        objectName: "projectOptions"; visible: s.tab===5; width: parent.width; y: 78; height: parent.height-y; clip: true
        contentWidth: availableWidth; contentHeight: 840
        Column {
            width: parent.width; spacing: 18
            Panel {
                width: parent.width; height: 180
                Heading { x: 22; y: 22; text: ui.t("Языки и проект") }
                Txt { x: 22; y: 86; font.pixelSize: 16; text: ui.languageTitle(s.source)+"         →         "+ui.languageTitle(s.target) }
                Btn { x: 315; y: 77; text: ui.t("Настройки языков"); onClicked: ui.cmd("settings") }
                Txt { x: 530; y: 86; color: ui.muted; text: ui.t("Смена пары открывает отдельный проект.") }
            }
            Panel {
                width: parent.width; height: 218
                Heading { x: 22; y: 22; text: ui.t("Запись в игру") }
                Column {
                    x: 22; y: 70; spacing: 8
                    Txt { text: ui.t("Куда сохранять"); color: ui.muted }
                    Choice { skin: tabs.ui; id: destination; width: 330; height: 38; model: [ui.t("Внутри мода"),ui.t("Отдельный патч")] }
                }
                Column {
                    x: 386; y: 70; spacing: 8
                    Txt { text: ui.t("Режим сборки"); color: ui.muted }
                    Choice { skin: tabs.ui; id: build; width: 260; height: 38; model: [ui.t("Автоматически"),ui.t("Полностью"),ui.t("Только изменения")] }
                }
                Txt { x: 22; y: 162; color: ui.blue; text: ui.t("Смена настроек не переносит файлы. Перед записью проверьте пути.") }
            }
            Panel {
                width: parent.width; height: 365
                Heading { x: 22; y: 22; text: ui.t("Дополнительные инструкции для LLM") }
                Row {
                    x: 22; y: 63; spacing: 8
                    Repeater {
                        model: ["inherit","custom","off"]
                        Btn { required property string modelData; required property int index; chosen: tabs.mode===modelData
                              text: ui.t(["Наследовать общие","Задать для мода","Не использовать"][index])
                              onClicked: tabs.mode=modelData }
                    }
                }
                ScrollView {
                    x: 22; y: 120; width: parent.width-44; height: 165
                    TextArea { id: guidance; readOnly: tabs.mode!=="custom"; opacity: tabs.mode==="off"?0.35:1
                               wrapMode: TextEdit.Wrap; font.pixelSize: 14; color: ui.ink; padding: 14; selectByMouse: true
                               background: Rectangle { color: ui.ghost; radius: 8; border.color: guidance.activeFocus?ui.accent:ui.borderColor } }
                }
                Txt { x: 22; y: 312; color: ui.muted; text: ui.t("Применяются при выгрузке и переводе через LLM. Сервисы Google, DeepL и Яндекс их не получают.") }
            }
        }
    }
}
