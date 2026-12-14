import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Item {
    id: page
    objectName: "settingsPage"
    required property var ui
    readonly property bool signedIn: steamAccount.data.connected || workshopAccount.data.connected
    property var config: preferences.data
    property var cfg: config.values
    readonly property var install: ui.s.games.find(game=>game.id===ui.s.game)
    property int tab: 0
    property var sections: ["Основные","Внешний вид","Перевод","Индексация","Связи переводов","Уведомления","Публикация","Базы и данные","Интеграции","Обновления"]
    property var symbols: ["settings","sun","translate","refresh","link","bell","export","database","plug","changes"]
    function language(code) {
        return ({simp_chinese:"ZH",braz_por:"PT",korean:"KO",spanish:"ES",german:"DE"})[code] || code.slice(0,2).toUpperCase()
    }
    function save(k,v) { let obj={}; obj[k]=v; preferences.apply(obj) }
    component Caption: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: page.ui.ink
        textFormat: Text.PlainText; verticalAlignment: Text.AlignVCenter
        wrapMode: Text.Wrap
    }
    component Note: Caption { color: page.ui.muted; font.pixelSize: 13; Layout.fillWidth: true }
    component Heading: Caption { font.bold: true; font.pixelSize: 17; Layout.fillWidth: true }
    component Btn: ControlButton { ui: page.ui; Layout.preferredHeight: 36; Layout.preferredWidth: 168 }
    component Pick: Choice { skin: page.ui; Layout.preferredWidth: Math.min(230,page.width*0.21) }
    component Input: FormField { skin: page.ui; Layout.fillWidth: true }
    component Card: Rectangle {
        id: card
        default property alias body: layout.data
        required property string title
        color: page.ui.panel; radius: 12; border.color: page.ui.borderColor
        Layout.fillWidth: true; implicitHeight: layout.implicitHeight+42
        ColumnLayout {
            id: layout; x: 21; y: 21; width: parent.width-42; spacing: 18
            RowLayout {
                Impl.IconImage { color: page.ui.blue; source: page.ui.ico(page.symbols[page.tab]); sourceSize.width: 17; sourceSize.height: 17 }
                Heading { text: page.ui.t(card.title) }
            }
        }
    }
    component Toggle: RowLayout {
        id: line
        required property string label
        required property string field
        property bool fallback: false
        Layout.fillWidth: true
        Caption { Layout.fillWidth: true; text: page.ui.t(line.label) }
        Switch {
            id: control; checked: page.cfg[line.field]===undefined?line.fallback:!!page.cfg[line.field]
            Accessible.name: page.ui.t(line.label)
            onClicked: page.save(line.field,checked)
            padding: 2
            indicator: Rectangle {
                implicitWidth: 40; implicitHeight: 22; radius: 11
                color: control.checked?page.ui.accent:page.ui.borderColor
                border.color: control.visualFocus?page.ui.blue:"transparent"
                Rectangle { width: 16; height: 16; y: 3; x: control.checked?21:3; radius: 8; color: "white" }
            }
        }
    }
    component LinkRow: RowLayout {
        required property string label
        required property string command
        Layout.fillWidth: true
        Caption { Layout.fillWidth: true; text: page.ui.t(parent.label) }
        Btn { text: page.ui.t("Открыть")+"    ›"; onClicked: page.ui.cmd(parent.command) }
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 20; spacing: 14
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Heading { text: ui.t("Настройки"); font.pixelSize: 23 }
            Caption {
                text: workshopAccount.data.connected ? "Workshop    "+workshopAccount.data.owner : steamAccount.data.connected ? steamAccount.data.account :
                      ui.t(steamAccount.data.installed?"SteamCMD установлен":"Steam Workshop")
                color: page.signedIn ? ui.green : ui.muted
                font.pixelSize: 13
            }
            Btn {
                objectName: "steamHeader"; symbol: "plug"; primary: !page.signedIn
                text: ui.t(page.signedIn?"Аккаунт Steam":"Войти в Steam")
                onClicked: ui.showSteam()
            }
        }
        Flow {
            Layout.fillWidth: true; Layout.preferredHeight: implicitHeight; spacing: 4
            Repeater {
                model: page.sections
                Btn {
                    required property int index
                    required property string modelData
                    symbol: page.symbols[index]
                    text: ui.t(modelData); width: measure.implicitWidth+44; height: 34
                    flat: true; chosen: page.tab===index
                    onClicked: { page.tab=index; scroll.contentItem.contentY=0 }
                    Text { id: measure; visible: false; font.family: "Segoe UI"; font.pixelSize: 14; text: parent.text }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: ui.borderColor }
        ScrollView {
            id: scroll
            Layout.fillWidth: true; Layout.fillHeight: true; clip: true
            contentWidth: availableWidth
            RowLayout {
                width: scroll.availableWidth-8; spacing: 16
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 820; Layout.alignment: Qt.AlignTop; spacing: 16
                    Card {
                        visible: page.tab===0; title: "Язык приложения"
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Язык интерфейса") }
                            Pick {
                                model: config.titles; currentIndex: config.locales.indexOf(cfg.ui_lang)
                                onActivated: page.save("ui_lang",config.locales[currentIndex])
                            }
                        }
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Язык оригинала") }
                            Pick { id: source; model: config.languages; currentIndex: config.codes.indexOf(cfg.source_lang) }
                        }
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Язык перевода") }
                            Pick { id: target; model: config.languages; currentIndex: config.codes.indexOf(cfg.target_lang) }
                        }
                        Btn {
                            primary: true; text: ui.t("Применить пару")
                            enabled: source.currentIndex!==target.currentIndex && source.currentIndex>=0 && target.currentIndex>=0
                            onClicked: preferences.apply({source_lang:config.codes[source.currentIndex],target_lang:config.codes[target.currentIndex]})
                        }
                    }
                    Card {
                        visible: page.tab===0; title: "При запуске"
                        LinkRow { label: "Мастер настройки"; command: "wizard" }
                        Toggle { label: "Проверять обновления приложения"; field: "check_updates_on_start" }
                        Toggle { label: "Продолжать бесплатный перевод после ожидания лимита"; field: "resume_free_on_start" }
                        Toggle { label: "Сверять мои публикации при открытии"; field: "check_workshop_on_open"; fallback:true }
                        Toggle { visible: ui.communityAvailable; label: "Предлагать Community Database"; field: "community_db_prompt_enabled" }
                    }
                    Card {
                        visible: page.tab===1; title: "Оформление"
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Тема") }
                            Pick { model: [ui.t("Как в системе"),ui.t("Светлая"),ui.t("Тёмная")]
                                currentIndex: ["system","light","dark"].indexOf(ui.s.theme)
                                onActivated: page.save("theme",["system","light","dark"][currentIndex]) }
                        }
                        Toggle { label: "Компактная боковая панель"; field: "collapsed" }
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Формат даты") }
                            Pick { objectName: "dateFormat"; model: ["31.12.2026","12/31/2026","2026.12.31"]
                                currentIndex: Math.max(0,["dmy","mdy","ymd"].indexOf(cfg.date_format))
                                onActivated: page.save("date_format",["dmy","mdy","ymd"][currentIndex]) }
                        }
                        Toggle { label: "Компактный режим таблицы"; field: "compact" }
                        Toggle { label: "Показывать обложки"; field: "show_covers_in_list"; fallback: true }
                    }
                    Card {
                        visible: page.tab===2; title: "Перевод"
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Куда сохранять") }
                            Pick {
                                model: [ui.t("Внутри мода"),ui.t("Отдельный патч")]; currentIndex: cfg.write_mode==="patch_mod"?1:0
                                onActivated: page.save("write_mode",currentIndex?"patch_mod":"in_mod")
                            }
                        }
                        Note { text: ui.t("Дополнительные указания для нейросети") }
                        TextArea {
                            id: guide; Layout.fillWidth: true; Layout.minimumHeight: 145
                            text: cfg.llm_instructions||""; color: ui.ink; selectByMouse: true
                            font.pixelSize: 14; padding: 12; wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
                            background: Rectangle { radius: 8; color: ui.ghost; border.color: guide.activeFocus?ui.accent:ui.borderColor }
                        }
                        Btn { text: ui.t("Сохранить"); primary: true; onClicked: page.save("llm_instructions",guide.text.trim()) }
                        LinkRow { label: "Настройка API"; command: "api" }
                    }
                    Card {
                        visible: page.tab===3; title: "Индексация"
                        Note { text: ui.t("Смена папки или языковой пары обновляет библиотеку. Для повторной проверки файлов нажмите F5.") }
                        Caption { text: ui.t("Папка Steam") }
                        Input { id: steam; text: cfg.steam_path||""; placeholderText: ui.t("Определить автоматически") }
                        Caption { text: ui.t("Общая папка игр вне Steam") }
                        RowLayout {
                            Layout.fillWidth: true
                            Input { id: gamesPath; objectName: "gamesPath"; text: cfg.games_path||""; placeholderText: ui.t("Выбрать папку") }
                            Btn { text: ui.t("Выбрать папку"); onClicked: gamesPath.text=preferences.folder(gamesPath.text) }
                        }
                        Caption { text: ui.t("Папка установки")+"    "+ui.s.gameName }
                        RowLayout {
                            Layout.fillWidth: true
                            Input { id: gameInstall; objectName: "gameInstallPath"; text: cfg.game_install_paths?.[ui.s.game]||""
                                placeholderText: ui.t("Определить автоматически") }
                            Btn { text: ui.t("Выбрать папку"); onClicked: gameInstall.text=preferences.folder(gameInstall.text) }
                        }
                        Note { objectName: "currentInstallStatus"
                            text: ui.installStatus(page.install?.install)+(page.install?.installPath?"\n"+page.install.installPath:"") }
                        Caption { visible: ui.s.game==="ck3"; text: ui.t("Локальные моды CK3") }
                        Input { id: local; visible: ui.s.game==="ck3"; text: cfg.local_mods_path||""; placeholderText: ui.t("Определить автоматически") }
                        Btn { objectName: "saveInstallPaths"; primary: true; text: ui.t("Применить пути")
                            onClicked: {
                                const paths=Object.assign({},cfg.game_install_paths)
                                if (ui.s.game && gameInstall.text.trim()) paths[ui.s.game]=gameInstall.text.trim()
                                else delete paths[ui.s.game]
                                preferences.apply({steam_path:steam.text.trim(),local_mods_path:local.text.trim(),
                                                   games_path:gamesPath.text.trim(),game_install_paths:paths})
                            } }
                        LinkRow { label: "Папки и источники"; command: "sources" }
                    }
                    Card {
                        visible: page.tab===4; title: "Моды-русификаторы CK3"
                        Toggle { label: "Учитывать моды-русификаторы"; field: "provider_detect" }
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Минимальная доля совпадений, %") }
                            SpinBox { from: 5; to: 100; value: Math.round(cfg.provider_min_ratio*100)
                                onValueModified: page.save("provider_min_ratio",value/100) }
                        }
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Минимум строк") }
                            SpinBox { from: 5; to: 5000; value: cfg.provider_min_keys; editable: true
                                onValueModified: page.save("provider_min_keys",value) }
                        }
                    }
                    Card {
                        visible: page.tab===5; objectName: "eventSettings"; title: "События в приложении"
                        Toggle { label: "Перевод сохранён"; field: "notify_translation"; fallback: true }
                        Toggle { label: "Изменения глоссария"; field: "notify_glossary"; fallback: true }
                        Toggle { label: "Настройки проекта"; field: "notify_settings"; fallback: true }
                        Toggle { label: "Проверка MCP"; field: "notify_mcp"; fallback: true }
                        Note { text: ui.t("Отключённые события останутся в истории. Сообщения об ошибках будут видны всегда.") }
                        LinkRow { label: "Центр уведомлений"; command: "events" }
                        LinkRow { label: "Задания"; command: "jobs" }
                    }
                    Card {
                        visible: page.tab===6; title: "Steam Workshop"
                        RowLayout {
                            Layout.fillWidth: true; spacing: 16
                            Note {
                                text: (workshopAccount.data.connected?"Steam Community    "+workshopAccount.data.owner+"\n":"")+
                                      (steamAccount.data.connected?"SteamCMD    "+steamAccount.data.account:
                                      ui.t(steamAccount.data.installed?"SteamCMD установлен. Войдите для публикации перевода.":"Установите SteamCMD и войдите в Steam для публикации перевода."))
                            }
                            Btn { objectName: "steamSettings"; symbol: "plug"; primary: !page.signedIn
                                text: ui.t(page.signedIn?"Управление входом":"Войти в Steam")
                                onClicked: ui.showSteam() }
                        }
                    }
                    Card {
                        visible: page.tab===6; title: "Шаблон публикации"
                        RowLayout {
                            Caption { Layout.fillWidth: true; text: ui.t("Название") }
                            Pick {
                                model: config.templates
                                currentIndex: Math.max(0,config.templates.indexOf(cfg.publication_title))
                                onActivated: page.save("publication_title",currentText)
                            }
                        }
                        Caption { text: ui.t("Описание") }
                        TextArea {
                            id: description; Layout.fillWidth: true; Layout.minimumHeight: 125
                            text: cfg.publication_description||""; selectByMouse: true; color: ui.ink
                            wrapMode: TextEdit.Wrap; font.pixelSize: 14; padding: 12; textFormat: TextEdit.PlainText
                            background: Rectangle { radius: 8; color: ui.ghost; border.color: description.activeFocus?ui.accent:ui.borderColor }
                        }
                        Btn { text: ui.t("Сохранить"); primary: true
                              onClicked: page.save("publication_description",description.text.trim()) }
                        Note { text: ui.t("Шаблон сохраняется локально. Отправка через SteamCMD подтверждается отдельно в карточке мода CK3.") }
                    }
                    Card {
                        visible: page.tab===7; title: "Базы и данные"
                        Toggle { objectName: "communityDatabaseSwitch"; visible: ui.communityAvailable
                            label: "Использовать Community Database для CK3"; field: "community_db_enabled" }
                        Note { objectName: "communityAvailability"; text: ui.t(ui.communityAvailable ?
                            "База загружается отдельно из Workshop. Не включайте её в плейсет." :
                            "База сообщества пока доступна только для Crusader Kings III.") }
                        LinkRow { label: "Состояние баз"; command: "storage" }
                        LinkRow { label: "Глоссарий и память переводов"; command: "glossary" }
                    }
                    Card {
                        visible: page.tab===8; title: "Интеграции"
                        LinkRow { label: "Настройка API"; command: "api" }
                        LinkRow { label: "MCP"; command: "mcp" }
                        LinkRow { label: "Плейсеты"; command: "playsets" }
                    }
                    Card {
                        visible: page.tab===9; title: "Обновления"
                        Caption { text: "LexLoom   "+ui.s.version }
                        Toggle { label: "Проверять обновления при запуске"; field: "check_updates_on_start" }
                        Btn { text: ui.t("Проверить обновления"); onClicked: ui.cmd("updates") }
                        LinkRow { label: "О программе"; command: "about" }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 550; Layout.minimumWidth: 300
                    Layout.alignment: Qt.AlignTop; spacing: 16
                    Card {
                        visible: page.tab===6; title: "Предпросмотр"
                        Caption {
                            objectName: "localPublication"; Layout.fillWidth: true; font.pixelSize: 16
                            text: preferences.publicationTitle(ui.s.active?ui.s.name:ui.t("Название мода"),
                                ui.s.target,cfg.publication_title||config.templates[0])+"\n\n"+description.text
                                +"\n\nLexLoom\nParadox Localization Manager"
                        }
                    }
                    Card {
                        visible: page.tab!==6; title: "Языковая пара"
                        Note { text: ui.t("Интерфейс и перевод используют разные настройки.") }
                        Rectangle {
                            Layout.fillWidth: true; implicitHeight: 78; color: ui.active; radius: 9
                            Heading { anchors.centerIn: parent; text: page.language(ui.s.source)+"   →   "+page.language(ui.s.target); color: ui.blue }
                        }
                        Note { text: ui.t("Существующие проекты сохранят свою пару.") }
                    }
                    Card {
                        title: "Связанные разделы"
                        LinkRow { label: "Настройка API"; command: "api" }
                        LinkRow { label: "Папки и источники"; command: "sources" }
                        LinkRow { label: "Уведомления"; command: "events" }
                    }
                }
            }
        }
        Note { text: config.notice; visible: !!text; color: ui.blue }
    }
}
