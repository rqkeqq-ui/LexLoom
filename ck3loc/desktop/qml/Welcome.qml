import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: screen
    color: dark ? "#1c1d20" : "#ffffff"; width: 864; height: 513
    readonly property bool dark: config.dark
    readonly property color panel: dark ? "#202125" : "#ffffff"
    readonly property color accent: dark ? "#527bbd" : "#3769b9"
    readonly property color active: dark ? "#2a3952" : "#e9eef8"
    readonly property color borderColor: dark ? "#35363e" : "#e4e4e9"
    readonly property color ink: dark ? "#e5e6eb" : "#242427"
    readonly property color muted: dark ? "#acafb9" : "#737680"
    readonly property color blue: dark ? "#95bbff" : "#285ba8"
    palette.base: panel; palette.text: ink
    palette.buttonText: ink; palette.windowText: ink
    readonly property int steps: 6
    property int step: 0
    property var discovery: ({})
    property var extras: wizard ? wizard.paths(game) : []
    property string problem: ""
    property var services: ["","google_free","bing_free","yandex_free","chatgpt","openai","external_llm"]
    function finish(skipping) {
        wizard.finish(game,lang,config.codes[from.currentIndex],config.codes[to.currentIndex],
            steam.text,local.text,writeMode.currentIndex?"in_mod":"patch_mod",community.checked,services[service.currentIndex],
            skipping ? step : steps-1, gamesPath.text)
    }
    function skipStepChanges() {
        switch(step) {
        case 0:
            localeBox.currentIndex=config.selected
            gameBox.currentIndex=Math.max(0,config.games.indexOf(config.game))
            local.text=config.folders[game]||""
            extras=wizard.paths(game)
            break
        case 1:
            steam.text=config.savedSteam
            gamesPath.text=config.gamesPath
            local.text=config.folders[game]||""
            extras=wizard.resetFolders(game)
            problem=""
            break
        case 2:
            to.currentIndex=config.codes.indexOf(config.first?config.targets[localeBox.currentIndex]:config.target)
            from.currentIndex=config.first?(to.currentIndex===0?4:0):config.codes.indexOf(config.source)
            writeMode.currentIndex=!config.first && config.write==="in_mod"?1:0
            manual=false
            break
        case 3:
            community.checked=!config.first && config.community
            break
        case 4:
            service.currentIndex=Math.max(0,services.indexOf(config.provider))
            break
        }
        advance()
    }
    function advance() {
        if(step===steps-1) finish()
        else { step++; check() }
    }
    Connections {
        target:wizard
        function onResults(data) { screen.discovery=data }
    }
    Connections {
        target:Qt.application
        function onStateChanged() { if(Qt.application.state===Qt.ApplicationActive && screen.step===3) screen.check() }
    }
    Component.onCompleted: check()
    property string lang: config.languages[Math.max(0,localeBox.currentIndex)]
    property string game: config.games[gameBox.currentIndex]
    property string status: ""
    property bool manual: false
    function t(v) { return wizard ? wizard.label(lang,v) : v }
    function check() {
        discovery={}
        wizard.probe(game,steam.text,local.text,config.codes[from.currentIndex],config.codes[to.currentIndex],gamesPath.text)
    }
    component LabelText: Text {
        font.family: "Segoe UI"; font.pixelSize: 13; color: screen.muted; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight; textFormat: Text.PlainText
    }
    component Select: Choice { skin: screen;
        id: field
        width: parent.width; height: 40; font.family: "Segoe UI"; font.pixelSize: 14
        background: Rectangle { radius: 7; color: screen.panel; border.color: field.activeFocus?screen.accent:screen.borderColor }
        displayText: formatOption(currentText)
        contentItem: LabelText { text: field.displayText; color: screen.ink; leftPadding: 8 }
    }
    component SetupActionButton: Button {
        id: control; property bool primary: false
        width: primary?250:144; height: 38
        contentItem: LabelText { text: control.text; horizontalAlignment: Text.AlignHCenter; color: primary?"white":screen.ink; font.weight: Font.DemiBold }
        background: Rectangle { radius: 8; color: control.primary?(control.hovered?"#3260a7":screen.accent):(control.hovered?screen.active:screen.panel); border.color: control.activeFocus?screen.blue:screen.borderColor }
        opacity: enabled?1:0.5
    }
    WeaveMark { x: 22; y: 20; width: 42; color: screen.blue }
    LabelText { x: 76; y: 14; height: 28; color: screen.ink; text: screen.t(["С какой игры хотите начать?","Проверка папок","Языки локализации","Глоссарий","Способ перевода","Открыть библиотеку"][screen.step]); font.pixelSize: 21; font.bold: true }
    LabelText { x: 76; y: 44; text: "LexLoom" }
    Rectangle {
        anchors.right: parent.right; anchors.rightMargin: 22; y: 24
        width: 64; height: 32; radius: 8; color: screen.active
        LabelText { anchors.centerIn: parent; color: screen.blue; text: (screen.step+1)+" / "+screen.steps }
    }
    Rectangle { y: 81; width: parent.width; height: 1; color: screen.borderColor }
    Column {
        visible:step===0; x:22; y:94; width:parent.width-44; spacing:8
        Row {
            spacing:12
            LabelText { text:screen.t("Язык программы"); height:40 }
            Select { id:localeBox; model:config.titles; width:240; currentIndex:config.selected
                onActivated: if(!screen.manual && config.first) { to.currentIndex=config.codes.indexOf(config.targets[currentIndex]); from.currentIndex=to.currentIndex===0?4:0 } }
        }
        Item { id:gameBox; property int currentIndex: Math.max(0,config.games.indexOf(config.game)); height:0 }
        Grid {
            columns:3; spacing:6
            Repeater {
                model:config.games
                SetupActionButton {
                    required property int index
                    required property string modelData
                    objectName:"setupGame_"+modelData
                    width:(screen.width-56)/3; height:45
                    primary:gameBox.currentIndex===index
                    text:(screen.discovery.installs?.[modelData]?"✓  ":"")+config.names[index]
                    onClicked:{
                        gameBox.currentIndex=index
                        local.text=config.folders[modelData]||""
                        extras=wizard.paths(modelData)
                        screen.check()
                    }
                }
            }
        }
    }
    Column {
        visible: screen.step===1; x: 22; y: 94; width: parent.width-44; spacing: 6
        LabelText { text: screen.t("Общая папка игр вне Steam") }
        Row {
            spacing: 12
            TextField { id: gamesPath; objectName: "setupGamesPath"; width: screen.width-200; height: 34; text: config.gamesPath
                selectByMouse: true; onEditingFinished: screen.check(); color: screen.ink
                background: Rectangle { radius: 7; color: screen.panel; border.color: gamesPath.activeFocus?screen.accent:screen.borderColor } }
            SetupActionButton { height: 34; text: screen.t("Выбрать папку")
                onClicked: { gamesPath.text=wizard.folder(gamesPath.text); screen.check() } }
        }
        LabelText { text: "Steam" }
        Row {
            spacing: 12
            TextField { id: steam; width: screen.width-200; height: 34; text: config.steam; selectByMouse: true; onEditingFinished: screen.check()
                color: screen.ink; background: Rectangle { radius: 7; color: screen.panel; border.color: steam.activeFocus?screen.accent:screen.borderColor } }
            SetupActionButton { height: 34; text: screen.t("Выбрать папку"); onClicked: { steam.text=wizard.folder(steam.text); screen.check() } }
        }
        LabelText { text: screen.t("Локальные моды") }
        Row {
            spacing: 12
            TextField { id: local; text:config.folders[screen.game]||""; width: screen.width-200; height: 34; placeholderText: screen.t("Автоматически"); selectByMouse: true; onEditingFinished: screen.check()
                color: screen.ink; placeholderTextColor: screen.muted; background: Rectangle { radius: 7; color: screen.panel; border.color: local.activeFocus?screen.accent:screen.borderColor } }
            SetupActionButton { height: 34; text: screen.t("Выбрать папку"); onClicked: { local.text=wizard.folder(local.text); screen.check() } }
        }
        Row {
            spacing:12
            SetupActionButton { text:screen.t("Добавить папку"); onClicked:{
                const path=wizard.folder("")
                if(!path) return
                screen.problem=(path===local.text || !wizard.addRoot(game,path))?screen.t("Папка недоступна или уже выбрана"):""
                screen.extras=wizard.paths(game)
            } }
            ListView {
                width:screen.width-218; height:44; clip:true; model:screen.extras
                delegate:Row {
                    required property int index
                    required property string modelData
                    LabelText { width:screen.width-276; height:36; text:modelData }
                    SetupActionButton { width:38; text:"×"; onClicked:{ wizard.removeRoot(game,index); screen.extras=wizard.paths(game) } }
                }
                ScrollBar.vertical:ScrollBar {}
            }
        }
    }
    Column {
        x: 22; y: 100; width: parent.width-44; spacing: 12; visible: screen.step===2
        LabelText { text:screen.t("Исходный язык")+"   →   "+screen.t("Язык перевода") }
        Row {
            spacing:12
            Select { id:from; width:(screen.width-56)/2; model:config.labels
                currentIndex:config.first?(to.currentIndex===0?4:0):config.codes.indexOf(config.source)
                onActivated:screen.manual=true }
            Select { id:to; width:(screen.width-56)/2; model:config.labels
                currentIndex:config.codes.indexOf(config.first?config.targets[config.selected]:config.target)
                onActivated:screen.manual=true }
        }
        LabelText { text: screen.t("Режим записи") }
        Select { id: writeMode; currentIndex:!config.first && config.write==="in_mod"?1:0; formatOption: v=>screen.t(v); model: ["Отдельный патч","Внутри мода"] }
    }
    Column {
        x:22; y:100; width:parent.width-44; spacing:12; visible:screen.step===3
        LabelText { color:screen.ink; text:screen.game!=="ck3"?screen.t("База сообщества пока доступна только для Crusader Kings III."):screen.t(({
            ready:discovery.terms?"Термины для выбранных языков":"Нет терминов для выбранных языков",
            invalid:"Ошибка чтения",incompatible:"Несовместимая версия",missing:"База не найдена",
            offline:"Steam недоступен",unsupported:"Не поддерживается"
        })[discovery.state]||"Проверка…")+"   "+(discovery.terms||0) }
        Row {
            spacing:12; visible:screen.game==="ck3"
            SetupActionButton { visible:discovery.state!=="ready"; width:250; text:screen.t("Открыть в Steam Workshop")
                onClicked:Qt.openUrlExternally(config.databaseUrl) }
            SetupActionButton { text:screen.t("Проверить снова"); onClicked:screen.check() }
        }
        CheckBox { id: community; checked:!config.first && config.community; visible: screen.game==="ck3"; text: screen.t("Использовать Community Database")
            indicator: Rectangle {
                x: 5; y: 6; width: 22; height: 22; radius: 5; border.color: screen.accent; color: community.checked?screen.accent:screen.panel
                LabelText { anchors.centerIn: parent; text: "✓"; color: "white"; visible: community.checked }
            }
            contentItem: LabelText { leftPadding: 34; color: screen.ink; height: 34; text: community.text }
        }
        LabelText { text: screen.t("Перевод запускается после подтверждения плана. Запись в игру — отдельная команда.") }
    }
    Column {
        x:22; y:100; width:parent.width-44; spacing:12; visible:screen.step===4
        Select { id:service; currentIndex:Math.max(0,screen.services.indexOf(config.provider))
            formatOption: v=>screen.t(v)
            model:["Оставить текущий способ","Google Translate","Bing Translator","Яндекс Переводчик","ChatGPT","OpenAI API","Внешняя LLM"] }
        LabelText { width:parent.width; wrapMode:Text.Wrap; text:screen.t("Проверка подключения и вход доступны в разделе «Настройка API». Для клиента чата откройте MCP.") }
        LabelText { width:parent.width; wrapMode:Text.Wrap; text:screen.t("Перевод запускается после подтверждения плана. Запись в игру — отдельная команда.") }
    }
    Column {
        x:22; y:100; width:parent.width-44; spacing:12; visible:screen.step===5
        LabelText { text:config.names[gameBox.currentIndex]; color:screen.ink; font.pixelSize:20 }
        LabelText { text:from.currentText+"   →   "+to.currentText+"     "+writeMode.displayText }
        LabelText { text:service.displayText }
        LabelText { width:parent.width; text:local.text||gamesPath.text||steam.text }
    }
    Rectangle {
        x:22; width:parent.width-44; height:70; y:parent.height-160; radius:8; color:screen.active
        LabelText { anchors.fill:parent; anchors.margins:10; color:screen.blue; wrapMode:Text.Wrap
            text:screen.step===1?(screen.problem||(discovery.unavailable?screen.t("Папка недоступна или уже выбрана"):
                [discovery.installs?.[screen.game], discovery.archives?.[screen.game] ?
                 screen.t("Распакуйте архив игры")+"\n"+discovery.archives[screen.game] : "",
                 ...(discovery.workshop||[])].filter(Boolean).join("\n")||screen.t("Можно продолжить без Steam. Папки можно изменить позже."))):
                screen.t([game==="ck3"?"CK3. Эталон совместимости":"Предварительный профиль. Библиотека и ручные правки.",
                    "",from.currentIndex===to.currentIndex?"Выберите разные языки":config.examples[from.currentIndex]+" → "+config.examples[to.currentIndex],
                    game!=="ck3"?"Предварительный профиль. Библиотека и ручные правки.":"База сообщества необязательна. Скачивается отдельно через Steam Workshop. Не включайте её в плейсет.",
                    "Платные сервисы могут списывать средства. Мастер не отправляет строки.",
                    "Повторить настройку можно в разделе «Настройки»."][screen.step]) }
    }
    Rectangle { y:parent.height-78; width:parent.width; height:1; color:screen.borderColor }
    Row {
        x:20; y:parent.height-58; spacing:8
        SetupActionButton { width:100; text:screen.t(screen.step?"Назад":"Закрыть")
            onClicked: { if(screen.step) {screen.step--; screen.check()} else wizard.reject() } }
        SetupActionButton { objectName:"skipSetup"; visible:screen.step<5; width:182; text:screen.t("Пропустить настройку"); onClicked:screen.finish(true) }
        SetupActionButton { objectName:"skipStep"; width:154; visible:screen.step<5; text:screen.t("Пропустить шаг")
            onClicked:screen.skipStepChanges() }
    }
    SetupActionButton { x:parent.width-222; y:parent.height-58; width:200; primary:true; enabled:from.currentIndex!==to.currentIndex
        objectName:"setupNext"; text:screen.t(screen.step===5?"Готово":"Далее"); onClicked:screen.advance() }
}
