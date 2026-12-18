import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Rectangle {
    id: root
    width: 1600; height: 1200
    property var s: bridge.presentation
    property var progress: bridge.progress
    property bool dark: s.dark
    property bool card: !!s.active
    readonly property bool communityAvailable: s.game==="ck3"
    onCommunityAvailableChanged: if (!communityAvailable) databasePanel.close()
    property bool collapsed: s.collapsed
    property int side: collapsed || width < 1400 ? 54 : 154
    property color ink: dark ? "#e5e6eb" : "#242427"
    property color muted: dark ? "#acafb9" : "#737680"
    property color borderColor: dark ? "#35363e" : "#e4e4e9"
    property color panel: dark ? "#202125" : "#ffffff"
    property color base: dark ? "#1c1d20" : "#f8f8fa"
    property color strip: dark ? "#1c1d20" : "#fafafa"
    property color ghost: dark ? "#282a31" : "#f6f7f9"
    property color active: dark ? "#2a3952" : "#e9eef8"
    property color blue: dark ? "#95bbff" : "#285ba8"
    property color accent: dark ? "#527bbd" : "#3769b9"
    property color green: dark ? "#7ed1a9" : "#218651"
    property color red: dark ? "#ee8787" : "#ce4343"
    property color amber: dark ? "#efb978" : "#a4661d"
    color: base
    palette.base: panel
    palette.window: panel
    palette.button: panel
    palette.buttonText: ink
    palette.text: ink
    palette.windowText: ink
    palette.toolTipBase: panel
    palette.toolTipText: ink
    palette.highlight: accent
    palette.highlightedText: "white"
    palette.placeholderText: muted
    readonly property string localeCode: s.uiLang
    readonly property var translations: ({locale:localeCode,strings:Object.create(null)})
    function t(v) {
        if (v===undefined || v===null) return ""
        if (translations.strings[v]===undefined) translations.strings[v]=bridge.translate(v)
        return translations.strings[v]
    }
    function installStatus(kind) {
        return t(({local:"Локальная установка",steam:"Установка Steam",archive:"Распакуйте архив игры"})[kind] || "Установка не найдена")
    }
    function num(n) {
        if (n===undefined || n===null || n<0) return "—"
        if (localeCode!=="ru" && typeof n==="number") return n.toLocaleString(Qt.locale(localeCode),"f",0)
        return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, " ")
    }
    function ruForm(n, one, few, many) {
        if (n%100>=11 && n%100<=14) return many
        if (n%10===1) return one
        return n%10>=2 && n%10<=4 ? few : many
    }
    function keyCount(n) {
        if (n===undefined || n===null || n<0) return "—"
        let unit = localeCode==="ru" ? ruForm(n,"ключ","ключа","ключей") : n===1 ? "ключ" : "ключей"
        return num(n)+" "+t(unit)
    }
    function cmd(k) { bridge.command(k) }
    function showSteam() { steamLogin.showForm() }
    function coverage(done,total) {
        if (!total) return "—"
        let percent=100*done/total
        if (percent>0 && percent<1) return "<1%"
        if (percent>99 && percent<100) return ">99%"
        return Math.floor(percent)+"%"
    }
    function patchCoverage(done,total,originals) {
        if (!total || done==null)
            return t(originals && originals.length>1?"Несколько оригиналов":"Покрытие неизвестно")
        return coverage(done,total)+"    "+num(done)+" / "+num(total)
    }
    function patchBreakdown(originals) {
        return (originals||[]).map(o=>o.name+"    "+patchCoverage(o.usable,o.eligible)).join("\n")
    }
    function formatStamp(value) {
        let time=/[T ](\d{2}:\d{2})/.exec(value||"")
        return formatDate(value)+(time?" "+time[1]:"")
    }
    function historyLabel(value) {
        let names={apply:"Применение",applied:"Применено",completed:"Завершено",manual:"Ручная правка",
                   running:"В работе",cancelled:"Отменено",failed:"Ошибка",paused:"Приостановлено",
                   draft:"Черновик",imported:"Импортировано",discarded:"Отклонено",remove:"Удаление",undo:"Отмена"}
        return t(names[value]||value||"—")
    }
    function languageTitle(code) {
        return ({english:"EN",russian:"RU",simp_chinese:"ZH",spanish:"ES",german:"DE",japanese:"JA",
                 french:"FR",polish:"PL",korean:"KO",braz_por:"PT"})[code] || (code||"").toUpperCase()
    }
    function providerTitle(key) {
        if (!key) return "—"
        const titles = {glossary:t("Только глоссарий, без сети"),google_free:"Google Translate",bing_free:"Bing Translator",google_web_free:"Google Translate Web",
            alibaba_free:"Alibaba Translate",yandex_free:t("Яндекс Переводчик"),openai:"OpenAI",chatgpt:"ChatGPT   "+t("Подписка"),
            claude:"Claude",external_llm:t("Внешняя LLM"),google:"Google Cloud",deepl:"DeepL",yandex:"Yandex Cloud"}
        return sourceNames[key] || titles[key] || key.replace(/_/g," ")
    }
    function formatDate(value) {
        if (!value) return "—"
        let m = /^(\d{4})-(\d\d)-(\d\d)/.exec(value)
        if (!m) return value
        if (s.dateFormat==="mdy") return [m[2],m[3],m[1]].join("/")
        if (s.dateFormat==="ymd") return [m[1],m[2],m[3]].join(".")
        return [m[3],m[2],m[1]].join(".")
    }
    function ico(n) { return n ? "icons/" + n + ".svg" : "" }
    function home() { if (s.system) root.cmd("home"); else if (card) bridge.back(); else bridge.selectMod("",0) }
    function filter(k) {
        editorView.clearFields()
        bridge.filterLines(k)
    }
    property var groups: ["all","translated","remaining","stale","external","errors"]
    property var sourceNames: ({native:t("Авторский"),external_mod:t("Сторонний перевод"),placeholder:t("Заглушки"),
        service:t("Машинный"),manual:t("Ручной"),vanilla:t("Игра"),llm:"LLM",unknown:t("Неизвестный источник"),
        stale:t("Устарело"),missing:t("Нет перевода"),invalid:t("Ошибки")})
    property var tileText: card ? ["Всего ключей","Переведено","Осталось","Устарело","Сторонние","Диагностика"]
                                 : ["Всего модов","Без перевода","Неполный","Переведено","Чужой перевод","Ошибки"]
    property var tileHint: card ? ["В оригинале", s.stats.eligible ? coverage(s.stats.translated,s.stats.eligible)+t(" покрытия") : "Покрытие",
                                     "Включая устар.","Обновить","Другим модом","Локализация"]
                                 : ["В библиотеке","0% покрытия","1–99% покрытия",s.game==="ck3"?"100% в индексе":"100% покрытия","Другими модами","Локализация"]
    Shortcut { sequence: "F5"; onActivated: bridge.refresh() }
    Shortcut { sequence: "Ctrl+F"; enabled: records.visible || !s.system; onActivated: { if (records.visible) records.focusSearch(); else if (card) { bridge.tab(1); editorView.focusSearch() } else library.focusSearch() } }
    Shortcut { sequence: "Ctrl+Shift+F"; onActivated: root.cmd("search") }
    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (games.visible) games.visible=false
            else if (steamLogin.visible) steamLogin.dismiss()
            else if (hubHost.item?.mine && s.authorTab && s.authorTab!=="overview")
                bridge.authorSection("","overview",0)
            else root.home()
        }
    }
    Shortcut { sequence: "Ctrl+1"; onActivated: root.home() }
    Shortcut { sequence: "Ctrl+2"; onActivated: root.cmd("glossary") }
    Shortcut { sequence: "Ctrl+3"; onActivated: root.cmd("settings") }
    Shortcut { sequence: "Ctrl+A"; enabled: library.visible && !library.typing; onActivated: bridge.selectMod("*",0) }

    component Caption: Text {
        font.family: "Segoe UI"; font.pixelSize: 13; color: root.ink
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter; textFormat: Text.PlainText
    }
    component Hit: AbstractButton {
        id: hit
        property color fill: "transparent"
        property color over: root.active
        property bool outlined: false
        property int rounding: 8
        hoverEnabled: true
        Accessible.name: text
        background: Rectangle {
            color: hit.hovered || hit.down ? hit.over : hit.fill
            radius: hit.rounding
            border.width: hit.visualFocus ? 2 : hit.outlined ? 1 : 0
            border.color: hit.visualFocus ? root.accent : root.borderColor
        }
    }
    Hit {
        id: brand; objectName: "brand"; width: root.side; height: 94
        text: "LexLoom"; onClicked: about.toggleMenu()
        Row {
            anchors.centerIn: parent
            width: parent.width-8
            spacing: 5
            WeaveMark {
                objectName: "weaveBrand"
                width: 40
                color: root.blue
            }
            Caption {
                visible: root.side > 60
                height: 40
                width: Math.max(0, parent.width-45)
                fontSizeMode: Text.HorizontalFit
                minimumPixelSize: 11
                text: brand.text
                font.pixelSize: 21
                font.weight: Font.Bold
                font.letterSpacing: -0.6
            }
        }
        SurfaceMenu {
            skin: root
            id: about; objectName: "brandMenu"; y: parent.height; width: 334
            SurfaceAction { skin: root; enabled: false; text: root.t("Программа") }
            SurfaceAction { skin: root; symbol: "overview"; text: root.t("О программе"); onTriggered: root.cmd("about") }
            SurfaceAction { skin: root; symbol: "book"; text: root.t("Руководство"); onTriggered: Qt.openUrlExternally(s.repository+"/blob/HEAD/docs/USER_GUIDE."+(s.uiLang==="ru"?"ru":"en")+".md") }
            SurfaceAction { skin: root; symbol: "link"; text: root.t("GitHub проекта"); onTriggered: Qt.openUrlExternally(s.repository) }
            SurfaceAction { skin: root; visible: root.communityAvailable; symbol: "database"; text: "Community Database"; onTriggered: Qt.openUrlExternally(s.databaseUrl) }
            SurfaceAction { skin: root; symbol: "diagnostics"; text: root.t("Сообщить об ошибке"); onTriggered: Qt.openUrlExternally(s.repository+"/issues") }
            SurfaceAction { skin: root; symbol: "refresh"; text: root.t("Проверить обновления"); onTriggered: root.cmd("updates") }
            MenuSeparator {
                leftPadding: 11; rightPadding: 11; verticalPadding: 8
                contentItem: Rectangle { implicitHeight: 1; color: root.borderColor }
            }
            SurfaceAction {
                id: developer; skin: root; enabled: false; symbol: "overview"; text: "LexLoom by rqke"
                contentItem: Item {
                    Caption {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.t("Разработчик"); color: root.muted; font.pixelSize: 13
                    }
                    Row {
                        anchors.right: parent.right; anchors.rightMargin: 6
                        anchors.verticalCenter: parent.verticalCenter; spacing: 6
                        WeaveMark { width: 20; color: root.blue }
                        Caption { height: 20; text: developer.text; color: root.blue; font.pixelSize: 13 }
                    }
                }
            }
            SurfaceAction { skin: root; symbol: "link"; text: "GitHub"; onTriggered: Qt.openUrlExternally(s.repository.slice(0,s.repository.lastIndexOf("/"))) }
            SurfaceAction { skin: root; symbol: "link"; text: "rqke.ru"; onTriggered: Qt.openUrlExternally("https://rqke.ru") }
            SurfaceAction { skin: root; symbol: "link"; text: "Telegram"; onTriggered: Qt.openUrlExternally("https://t.me/rqke_dev") }
            SurfaceAction { skin: root; symbol: "idea"; text: root.t("Поддержать проект"); onTriggered: Qt.openUrlExternally(s.repository+"/blob/main/docs/SUPPORT.md") }
        }
    }

    Rectangle {
        id: topBar; objectName: "topbar"
        visible: s.system!=="patch" && s.system!=="patchHub"
        x: root.side; width: root.width-x; height: 94; color: root.strip
        property real ratio: (width-4)/1442
        property real tile: Math.min(98, (width - 4)*0.073)
        property real rest: (width-4-6*(tile+4))/830
        readonly property real compactSpace: Math.max(0, Math.min(1, (0.84-rest)/0.24))
        Row {
            x: 2; y: 4; spacing: 4
            Repeater {
                model: 6
                Hit {
                    id: metric
                    required property int index
                    width: topBar.tile; height: 84; rounding: 10
                    text: root.t(root.tileText[index])
                    readonly property bool diagnostic: root.card && index === 5
                    property bool selected: diagnostic ? s.tab === 3 : root.card ?
                        s.tab === 1 && s.group === root.groups[index] : root.progress.category === index
                    property color semantic: [root.accent,root.card?root.green:root.red,root.amber,root.card?root.amber:root.green,root.accent,root.red][index]
                    background: Rectangle {
                        color: metric.hovered ? root.active : root.panel; radius: 10
                        border.color: metric.selected || metric.visualFocus ? metric.semantic : root.borderColor
                        border.width: metric.selected || metric.visualFocus ? 2 : 1
                    }
                    Caption {
                        x: 8; y: 6; width: parent.width- (symbol.visible ? 30 : 14); height: 26
                        text: metric.text.replace(" ","\n"); font.pixelSize: 11; wrapMode: Text.WordWrap; maximumLineCount: 2; color: root.muted
                        fontSizeMode: Text.Fit; minimumPixelSize: 9
                    }
                    Impl.IconImage {
                        id: symbol; visible: parent.width>89; x: parent.width-23; y: 12; width: 15; height: 15
                        color: metric.index===0 || metric.index===4 ? root.blue : metric.semantic
                        source: root.ico((root.card ? ["lines","full","none","refresh","link","warning"] :
                                          ["all","none","partial","full","link","warning"])[metric.index])
                    }
                    Caption {
                        x: 8; y: 29; height: 32; width: parent.width-14
                        text: root.num(metric.diagnostic ? s.issueCount : root.card ?
                                       s.stats[root.groups[metric.index]] : root.progress.totals[metric.index])
                        font.pixelSize: root.card ? 24 : 26; font.weight: Font.DemiBold
                        fontSizeMode: Text.HorizontalFit; minimumPixelSize: 12
                    }
                    Caption {
                        x: 8; y: parent.width<83 ? 58 : 61; height: parent.width<83 ? 24 : 15
                        width: parent.width-12; font.pixelSize: 10
                        color: root.muted; text: root.t(root.tileHint[metric.index])
                        wrapMode: Text.WordWrap; maximumLineCount: 2
                        fontSizeMode: Text.Fit; minimumPixelSize: 9
                    }
                    onClicked: {
                        if (diagnostic) bridge.tab(3)
                        else if (root.card) root.filter(root.groups[index])
                        else bridge.categoryFilter(index)
                    }
                }
            }
            Hit {
                id: game; objectName: "gameChooser"
                width: (root.card ? 196 : 177)*topBar.rest - (root.card ? 27 : 8)*topBar.compactSpace
                height: 84; rounding: 10
                fill: root.card?root.ghost:"#29333a"; over: "#35434d"; text: root.card?s.name:s.gameName
                enabled: !root.card
                onClicked: if (!root.card) games.visible=true
                Image { visible: !root.card; anchors.fill: parent; anchors.margins: 1
                    source: s.games.find(g=>g.id===s.game)?.cover || root.ico("landscape")
                    sourceSize.width: 420; asynchronous: true; fillMode: Image.PreserveAspectCrop
                    clip: true; opacity: 0.21 }
                Column {
                    objectName: "modHeading"; anchors.centerIn: parent; spacing: 6; width: parent.width-16
                    Caption {
                        width: parent.width; horizontalAlignment: Text.AlignHCenter; color: root.card?root.ink:"white"
                        font.weight: Font.DemiBold; font.pixelSize: root.card?14:16; text: root.card ? s.name : s.game==="ck3"?"CRUSADER\nKINGS III":s.gameName.toUpperCase()
                        fontSizeMode: Text.HorizontalFit; minimumPixelSize: 12
                        maximumLineCount: 2; wrapMode: Text.WordWrap
                    }
                    Impl.IconImage {
                        visible: !root.card; anchors.horizontalCenter: parent.horizontalCenter
                        color: "white"; source: root.ico("down"); width: 16; height: 14
                    }
                    Row {
                        visible: root.card; anchors.horizontalCenter: parent.horizontalCenter; spacing: 5
                        Repeater {
                            model: [s.active,root.languageTitle(s.source)+" → "+root.languageTitle(s.target)]
                            Rectangle {
                                visible: index===1 || parent.parent.width>=148
                                width: Math.min(82,chip.implicitWidth+12); height: 20; radius: 5
                                color: index?root.active:root.panel
                                Caption { id: chip; anchors.centerIn: parent; width: parent.width-10
                                    text: modelData||""; font.pixelSize: 11; color: index?root.blue:root.muted }
                            }
                        }
                    }
                }
            }
            Repeater {
                model: 6
                Hit {
                    id: action
                    objectName: command==="api"?"apiStatus":command==="playset"?"playsetButton":""
                    required property int index
                    property bool primary: index===1
                    property bool alternate: root.card && index===2
                    property string command: (root.card ? ["refresh","translate","lookup","openFolder","workshop","notes"] :
                                                           ["refresh","batch","folder","playset","api","notes"])[index]
                    width: Math.max(42,(root.card?[87,145,118,83,89,88]:[93,158,96,100,98,84])[index]*topBar.rest
                                    -4*(1-topBar.rest)+(root.card?[8,-2,15,0,9,-3]:[13,0,0,-3,3,-5])[index]*topBar.compactSpace)
                    height: 84; rounding: 10; outlined: !primary
                    fill: primary ? root.accent : alternate && !root.dark ? "#dff3ed" : root.panel
                    over: primary ? "#447bd1" : root.active
                    text: (root.card ? ["Обновить","Быстрый перевод","Поиск русификатора","Папки","Workshop","Уведомления"] :
                          [root.progress.complete?"Сканировать":"Индексация",root.progress.selected ? root.t("Перевести выбранные (")+root.progress.selected+")":"Перевести\nбез перевода","Папки модов",s.setName||"Все","API Status","Уведомления"])[index]
                    Column {
                        anchors.centerIn: parent; spacing: 4; width: parent.width-4
                        Impl.IconImage {
                            color: action.primary?"white":action.alternate?(root.dark?"#87e3cc":root.green):root.muted
                            anchors.horizontalCenter: parent.horizontalCenter
                            source: root.ico((root.card?["refresh","translate","link","folder","export","bell"]:
                                                        ["refresh","translate","sources","playsets","plug","bell"])[action.index])
                            width: 18; height: 18
                        }
                        Caption {
                            width: parent.width; horizontalAlignment: Text.AlignHCenter; font.pixelSize: 12
                            color: action.primary ? "white" : action.alternate ? (root.dark?"#87e3cc":root.green) : root.ink
                            wrapMode: Text.WordWrap; maximumLineCount: 3
                            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 10
                            text: action.index===5 ? String(s.notes) : root.t(action.text)
                        }
                        Caption {
                            width: parent.width; visible: action.command==="api"; text: root.providerTitle(s.provider); elide: Text.ElideRight
                            horizontalAlignment: Text.AlignHCenter; font.pixelSize: 10; color: root.muted
                            wrapMode: Text.WordWrap; maximumLineCount: 2
                            fontSizeMode: Text.HorizontalFit; minimumPixelSize: 9
                        }
                    }
                    HoverHint { skin: root; hovered: action.hovered && !action.down && !plays.opened; label: root.t(action.text) }
                    onClicked: {
                        if (command==="refresh") root.card ? bridge.refreshMod(s.active) : bridge.refresh()
                        else if(command==="playset") { plays.parent=action; plays.toggleMenu() }
                        else if(command==="api") {
                            connectionsPanel.parent=action
                            connectionsPanel.visible=!connectionsPanel.visible
                        }
                        else if(command==="folder") root.cmd("sources")
                        else if(command==="notes") root.cmd("events")
                        else root.cmd(command)
                    }
                }
            }
        }
    }

    SurfaceMenu {
        id: plays; skin: root; y: parent.height+4
        SurfaceAction { skin: root; text: root.t("Все моды"); checked: !s.playset; onTriggered: bridge.selectPlayset("") }
        Repeater {
            model: s.playsets
            SurfaceAction { skin: root; required property var modelData; text: (modelData.active?"●  ":"")+modelData.name
                            checked: s.playset===modelData.id; onTriggered: bridge.selectPlayset(modelData.id) }
        }
        SurfaceAction { skin: root; text: root.t("Плейсеты лаунчера")+"   ›"; onTriggered: root.cmd("playsets") }
    }
    Rectangle {
        id: rail; objectName: "rail"; y: 94; width: root.side; height: root.height-126; color: root.base
        Rectangle { width: 1; height: parent.height; anchors.right: parent.right; color: root.borderColor }
        component Nav: Hit {
            id: navItem
            property string symbol
            property string target
            x: 5; width: root.side-11; height: 39
            property bool selected: target===(s.system==="records"?records.group[1]:(s.system||"home"))
            fill: selected ? root.active : "transparent"
            Impl.IconImage { color: root.muted; x: 8; anchors.verticalCenter: parent.verticalCenter; source: root.ico(navItem.symbol); width: 17; height: 17 }
            Caption {
                visible: root.side>60; x: 35; width: parent.width-41; height: parent.height; wrapMode: Text.WordWrap
                text: root.t(navItem.text); font.pixelSize: 13; color: navItem.selected ? root.blue : root.muted
            }
            HoverHint { skin: root; hovered: navItem.hovered && root.side<60; label: root.t(navItem.text) }
            onClicked: {
                if (target==="theme") themes.toggleMenu()
                else if (target==="community") databasePanel.visible=!databasePanel.visible
                else if (target==="home") root.home()
                else if(target==="collapse") preferences.apply({collapsed:!root.collapsed})
                else root.cmd(target)
            }
        }
        Column {
            y: 6; spacing: 2
            Nav { text: "Библиотека"; symbol: "library"; target: "home" }
            Nav { text: s.target==="russian"?"Русификаторы":"Переводы"; symbol: "link"; target: "patchHub" }
            Nav { text: "Глоссарий"; symbol: "book"; target: "glossary" }
            Nav { text: "Настройка API"; symbol: "plug"; target: "api" }
            Nav { text: "MCP"; symbol: "mcp"; target: "mcp" }
            Nav { text: "Указать путь к кастомным папкам"; symbol: "sources"; target: "sources"; height: 63 }
            Nav { text: "Настройки"; symbol: "settings"; target: "settings" }
        }
        Column {
            anchors.bottom: parent.bottom; anchors.bottomMargin: 4; spacing: 2
            Rectangle { x: 5; height: 1; width: root.side-11; color: root.borderColor }
            Nav { id: databaseButton; objectName: "communityStatus"; visible: root.communityAvailable
                text: "База данных"; symbol: "database"; target: "community"; height: 50
                Rectangle { x: 21; y: 29; width: 8; height: 8; radius: 4; color: databasePanel.statusColor }
                Caption { visible: root.side>60; x: 35; y: 33; width: parent.width-40; font.pixelSize: 10
                    text: databasePanel.statusText; color: databasePanel.statusColor }
            }
            Nav { id: themeButton; objectName: "themeButton"; text: "Тема"; symbol: "sun"; target: "theme" }
            Nav { text: "Свернуть"; symbol: "collapse"; target: "collapse" }
            Rectangle { x: 10; height: 1; width: root.side-22; color: root.borderColor }
            Item {
                height: 38; width: root.side
                Caption { x: 9; height: 38; text: (root.side>60 && !s.updateReminder.version?root.t("Версия")+"   ":"")+s.version
                    visible: root.side>60 || !s.updateReminder.version; font.pixelSize: 12; color: root.muted }
                ControlButton { ui: root; objectName: "updateReminder"; anchors.right: parent.right; anchors.rightMargin: 5
                    visible: !!s.updateReminder.version; width: root.side>60?94:44; height: 34
                    text: root.side>60?root.t("Обновить"):""; symbol: root.side>60?"":"refresh"; chosen: true
                    onClicked: root.cmd("showUpdate") }
            }
        }
    }
    SurfaceMenu {
        id: themes; skin: root; parent: themeButton; y: -height
        Repeater {
            model: ["system","light","dark"]
            SurfaceAction { required property string modelData; required property int index
                skin: root; symbol: ["settings","sun","moon"][index]
                text: root.t(["Как в системе","Светлая","Тёмная"][index])
                checked: root.s.theme===modelData
                onTriggered: preferences.apply({theme:modelData}) }
        }
    }
    ConnectionsPanel { id: connectionsPanel; ui: root }
    DatabasePanel { id: databasePanel; ui: root; parent: databaseButton; y: -height }
    Item {
        id: workspace; objectName: "workspace"; x: root.side; y: topBar.visible?94:0
        width: root.width-x; height: root.height-y-32; clip: true
        Library { id: library; anchors.fill: parent; visible: (!root.card && (!s.system || s.section==="links")) || (s.libraryPlan && s.system==="quick"); ui: root }
        Editor { id: editorView; anchors.fill: parent; visible: root.card && !s.libraryPlan && (!s.system || s.section==="links" || s.system==="quick" || taskHost.exporting); ui: root }
        ConnectionPage { anchors.fill: parent; visible: s.system==="mcp"; ui: root }
        Loader {
            id: hubHost; anchors.fill: parent; visible: root.s.system==="patchHub"
            active: visible || root.s.hubReturn
            sourceComponent: PatchHub { ui: root }
        }
        RecordsPage { id: records; anchors.fill: parent; visible: s.system==="records" && s.section!=="links"; ui: root }
        Loader {
            anchors.fill: parent; active: root.s.system==="patch"
            sourceComponent: PatchPage { ui: root }
        }
        component CachedPage: Loader {
            anchors.fill: parent
            active: false
            onVisibleChanged: if (visible) active=true
            Component.onCompleted: if (visible) active=true
        }
        CachedPage {
            visible: root.s.system==="api"
            sourceComponent: ApiPage { ui: root }
        }
        CachedPage {
            visible: root.s.system==="settings"
            sourceComponent: SettingsPage { ui: root }
        }
        Column {
            visible: s.system==="about"; anchors.centerIn: parent; spacing: 16
            WeaveMark {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 76
                color: root.blue
            }
            Caption { anchors.horizontalCenter: parent.horizontalCenter; text: "LexLoom"; font.bold: true; font.pixelSize: 26 }
            Caption { text: "LexLoom by rqke    "+s.version; color: root.muted; font.pixelSize: 16 }
            ControlButton {
                anchors.horizontalCenter: parent.horizontalCenter; ui: root; width: 220; height: 38
                text: root.t("Проверить обновления"); onClicked: root.cmd("updates")
            }
        }
    }
    Rectangle {
        objectName: "footer"; y: root.height-32; height: 32; width: root.width; color: root.strip
        Rectangle { width: parent.width; height: 1; color: root.borderColor }
        Rectangle { x: 10; y: 13; width: 7; height: 7; radius: 4; color: root.progress.complete?root.green:root.amber }
        Caption { x: 29; height: 32; width: parent.width-400-receipt.width; font.pixelSize: 12; color: root.muted
            text: (root.progress.complete ? root.t("Индекс готов") : root.t("Индексация"))+"    "+root.progress.ready+" / "+root.progress.found+"    "+s.message }
        Hit {
            id: receipt; objectName: "backgroundWorkshopReceipt"
            visible: !!s.backgroundItem; x: parent.width-370-width; width: visible?192:0; height: 32
            text: root.t("Открыть в Workshop"); onClicked: bridge.openWorkshopItem(s.backgroundItem)
            Caption { anchors.centerIn: parent; color: root.blue; text: "Workshop    "+s.backgroundItem; font.pixelSize: 12 }
        }
        Hit { x: parent.width-370; width: 160; height: 32; text: "MCP"; onClicked: root.cmd("mcp")
            Caption { anchors.centerIn: parent; color: root.muted; text: "MCP    stdio"; font.pixelSize: 12 } }
        Hit { id:taskButton; objectName: "translationDrawer"; x: parent.width-200; width: 190; height: 32; text: "Переводы"
            onClicked: taskDrawer.visible?taskDrawer.close():taskDrawer.open()
            Row { anchors.centerIn: parent; spacing: 10
                Caption { color: tasks.processes.length?root.blue:root.muted
                    text: root.t("Переводы")+(tasks.processes.length?"   "+tasks.processes.length:""); font.pixelSize: 12 }
                Impl.IconImage { source: root.ico("down"); rotation: taskDrawer.visible?0:180; width: 16; height: 16; color: root.muted }
            }
        }
    }
    Popup {
        id: taskDrawer; parent:taskButton; x: parent.width-width-2; y: -height-8
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        width: Math.min(544,root.width-32); height: Math.min(root.height-60,120+Math.min(4,Math.max(1,tasks.processes.length))*162)
        padding: 16; focus: true
        background: Rectangle { radius: 12; color: root.panel; border.color: root.borderColor }
        contentItem: Column {
            objectName: "backgroundJobs"; spacing: 12
            Caption { text: root.t("Фоновые переводы"); font.weight: Font.DemiBold; font.pixelSize: 17 }
            ListView {
                id: processList; width: parent.width; height: parent.height-82; clip: true
                model: tasks.processes.length
                ScrollBar.vertical: ScrollBar {}
                Caption { visible: !processList.count; anchors.centerIn: parent; color: root.muted; text: root.t("Нет фоновых заданий") }
                delegate: Item {
                    required property int index
                    readonly property var modelData: tasks.processes[index]||({})
                    width: processList.width-10; height: 162
                    readonly property bool running: ['running','stopping'].includes(modelData.state)
                    property double now: Date.now()/1000
                    Timer { running: !!modelData.until; interval:500; repeat:true; onTriggered:parent.now=Date.now()/1000 }
                    readonly property color tone: modelData.until?root.amber:modelData.state==="error"?root.red:modelData.state==="done"?root.green:running?root.blue:root.amber
                    Caption { width: parent.width-126; text: modelData.name||""; font.weight: Font.DemiBold; font.pixelSize:15 }
                    Caption { y: 23; width: parent.width-126; color: root.muted
                        text: [(modelData.game||"").toUpperCase(),root.providerTitle(modelData.provider), modelData.model].filter(Boolean).join("    ") }
                    Caption { y: 46; width:parent.width-126; color: tone; font.weight:Font.DemiBold
                        text: modelData.until?root.t("Лимит запросов")+"    "+Math.max(0,Math.ceil(modelData.until-now))+" "+root.t("с")+"    "+root.t("Повтор")+" "+(modelData.attempt||1)+"/3":
                              root.t(({running:"Переводится",stopping:"Останавливается",paused:"На паузе",done:"Готово",partial:"Частично",stopped:"Остановлено",error:"Ошибка"})[modelData.state])+
                            (running && modelData.rate?"    "+modelData.rate+" "+root.t("строк/мин")+(modelData.eta?"    ≈ "+modelData.eta+" "+root.t("с"):""):"") }
                    Caption { y:72; width:parent.width; font.pixelSize:13
                        text: root.t("Готово")+"  "+root.num(modelData.ready)+" / "+root.num(modelData.total)+
                            "     "+root.t("Обработано")+"  "+root.num(modelData.done)+"     "+root.t("Ошибки")+"  "+root.num(modelData.errors) }
                    Rectangle { y: 96; width: parent.width; height: 5; radius: 3; color: root.ghost
                        Rectangle { width: parent.width*Math.min(1,(modelData.ready||0)/Math.max(1,modelData.total||1))
                            height: 5; radius: 3; color: tone } }
                    Caption { y:109; color:root.muted; width:parent.width; font.pixelSize:13
                        text: root.t("Запросы")+"  "+root.num(modelData.requests)+" / "+root.num(modelData.planned)+"    "+(modelData.until?root.t("Автопродолжение включено"):modelData.message||"")
                        HoverHandler { id: statusHover }
                        HoverHint { skin:root; hovered:statusHover.hovered; label:modelData.message||"" } }
                    Rectangle { y:143; width:parent.width; height:1; color:root.borderColor }
                    ControlButton { ui: root; anchors.right: parent.right; width: 110; height: 34
                        text: root.t(modelData.foreground?"Свернуть":"Открыть")
                        enabled: !!modelData.foreground || (!root.s.busy && !["task","quick","bulk","publication"].includes(root.s.system))
                        onClicked: { taskDrawer.close(); if(modelData.foreground) tasks.minimize(); else tasks.restore(modelData.id) } }
                    ControlButton { ui: root; anchors.right: parent.right; y: 40; width: 110; height: 34
                        visible: parent.running; enabled: modelData.state==="running"; text: root.t("Остановить")
                        onClicked: tasks.stopBackground(modelData.id) }
                }
            }
            ControlButton { ui: root; text: root.t("История переводов"); width: parent.width; height: 36
                enabled: !root.s.busy; onClicked: { taskDrawer.close(); root.cmd("jobs") } }
        }
    }
    Rectangle {
        id: offerBanner; objectName: "offerBanner"
        visible: !!s.offer.kind && (!community || root.communityAvailable) && (!s.system || ["settings","about"].includes(s.system))
        property bool community: s.offer.kind==="community"
        x: 12; y: parent.height-height-86
        width: 540; height: info.height+32; radius: 12; color: root.panel; border.color: root.borderColor
        MouseArea { anchors.fill: parent }
        Column {
            id: info; x: 16; y: 16; width: parent.width-32; spacing: 12
            Caption { font.weight: Font.DemiBold; font.pixelSize: 16
                text: offerBanner.community?"Community Database":root.t("Новая версия")+"    "+s.version+"   →   "+(s.offer.version||"") }
            Flickable {
                width: parent.width; height: Math.min(notes.implicitHeight,220); clip: true
                contentHeight: notes.implicitHeight; ScrollBar.vertical: ScrollBar {}
                Caption { id: notes; width: parent.width-16; wrapMode: Text.Wrap; text: s.offer.notes||""; color: root.muted }
            }
            Row {
                spacing: 8
                ControlButton { ui: root; height: 36; width: 170; primary: true
                    text: offerBanner.community?"Steam Workshop":root.t("Обновить"); onClicked: root.cmd("openOffer") }
                ControlButton { ui: root; height: 36; width: 206
                    text: root.t(offerBanner.community?"Больше не показывать":"Пропустить текущую версию"); onClicked: root.cmd("skipOffer") }
                ControlButton { ui: root; height: 36; width: 116; text: root.t("Позже"); onClicked: root.cmd("dismissOffer") }
            }
        }
    }
    Loader {
        id: taskHost
        visible: root.s.system==="task"
        readonly property bool exporting: visible && tasks.data.kind==="export"
        x: exporting?0:workspace.x; y: exporting?0:workspace.y
        width: exporting?root.width:workspace.width; height: exporting?root.height:workspace.height
        active: false
        onVisibleChanged: if (visible) active=true
        sourceComponent: TaskPage { ui: root }
    }
    Loader {
        active: s.system==="quick" || s.system==="bulk"
        readonly property bool bulk: s.system==="bulk"
        x: bulk?workspace.x:0; y: bulk?workspace.y:0
        width: bulk?workspace.width:root.width
        height: bulk?workspace.height:root.height
        sourceComponent: PlanPage { ui: root }
    }
    Loader {
        anchors.fill: parent; visible: root.s.system==="records" && root.s.section==="links"
        active: visible || !!root.s.patch.fromSearch || root.s.searchReturn
        sourceComponent: TranslationSearch { ui: root }
    }
    Loader {
        anchors.fill: parent; visible: root.s.system==="publication"; active: visible && !!root.s.publication.pages
        sourceComponent: PublicationPage { ui: root }
    }
    GameChooser {
        id: games; ui: root; visible: false; anchors.fill: parent
        onSelected: id => {
            visible=false
            if (id!==root.s.game) { library.reset(); bridge.choose(id); root.cmd("home") }
        }
    }
    WorkshopLogin { id: communityLogin; ui:root }
    SteamLogin { id: steamLogin; ui: root; anchors.fill: parent }
}
