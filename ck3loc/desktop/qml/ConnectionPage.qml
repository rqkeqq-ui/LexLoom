import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: page
    objectName: "connectionPage"
    required property var ui
    property var s: ui.s
    property var cfg: s.connection || {}
    property int section: 0
    property bool english: false
    onVisibleChanged: if (visible && section===3) bridge.workshopQueue("")
    component LabelText: Text {
        color: page.ui.ink
        font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
    }
    component Panel: Rectangle {
        radius: 12; color: page.ui.panel
        border.color: page.ui.borderColor
    }
    component ConnectionPageButton: ControlButton { ui: page.ui }
    component Example: Panel {
        id: example
        required property string title
        required property string value
        required property string copyLabel
        property bool prompt: false
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 20; spacing: 15
            RowLayout {
                Layout.fillWidth: true
                LabelText { text: example.title; font.pixelSize: 17; font.bold: true; Layout.fillWidth: true }
                Repeater {
                    model: example.prompt && cfg.language!=="en" ? [(cfg.language||"").toUpperCase(), "EN"] : []
                    ConnectionPageButton {
                        required property int index
                        required property string modelData
                        Layout.preferredWidth: 64; Layout.preferredHeight: 34; text: modelData
                        chosen: page.english === (index===1); flat: true
                        onClicked: page.english = index===1
                    }
                }
            }
            LabelText { visible: !example.prompt; text: ui.t("Универсальная конфигурация stdio"); color: ui.muted }
            Rectangle {
                radius: 9; color: example.prompt ? ui.ghost : "#243043"
                Layout.fillHeight: true; Layout.fillWidth: true
                ScrollView {
                    anchors.fill: parent; anchors.margins: 10; clip: true
                    TextArea {
                        id: preview
                        text: example.value; readOnly: true; selectByMouse: true
                        textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap
                        font.family: example.prompt?"Segoe UI":"Consolas"; font.pixelSize: 14
                        color: example.prompt ? ui.ink : "white"; background: null
                        onTextChanged: cursorPosition = 0
                    }
                }
            }
            ConnectionPageButton {
                Layout.preferredHeight: 37; Layout.preferredWidth: 300
                symbol: "copy"; primary: true; text: copied.running ? ui.t("Скопировано") : example.copyLabel
                enabled: !!example.value
                onClicked: { bridge.copyConnection(example.prompt ? (page.english ? "english" : "prompt") : "json"); copied.restart() }
                Timer { id: copied; interval: 1800 }
            }
        }
    }

    AgentPreferences { id: prefs; ui: page.ui }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 20; spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Column {
                Layout.fillWidth: true; spacing: 7
                LabelText { text: "MCP"; font.pixelSize: 23; font.bold: true }
                LabelText { text: ui.t("Локальное подключение агента к менеджеру локализации"); color: ui.muted }
            }
            ConnectionPageButton {
                objectName: "agentInbox"; text: ui.t("Входящие MCP"); symbol: "exchange"
                Layout.preferredWidth: 184; Layout.preferredHeight: 40; onClicked: ui.cmd("inbox")
            }
            ConnectionPageButton {
                Layout.preferredWidth: 230; Layout.preferredHeight: 40
                primary: true; enabled: !s.mcpChecking
                text: ui.t(s.mcpChecking?"Проверка…":"Проверить подключение")
                onClicked: ui.cmd("checkMcp")
            }
        }
        Row {
            spacing: 6
            Repeater {
                model: ["Подключение","Инструменты","Доступ и журнал"]
                ConnectionPageButton {
                    required property int index
                    required property string modelData
                    flat: true; chosen: page.section===index; text: ui.t(modelData)
                    width: Math.min(146,(page.width-390)/3); height: 34; onClicked: page.section=index
                }
            }
            ConnectionPageButton {
                objectName: "workshopQueue"; visible: s.game==="ck3"; width: 180; height: 34
                chosen: page.section===3; flat: true; text: "Steam Workshop"; symbol: "export"
                onClicked: { page.section=3; bridge.workshopQueue("") }
            }
            ConnectionPageButton {
                objectName: "translationQueue"; width: 146; height: 34
                chosen: page.section===4; flat: true; text: ui.t("Очередь переводов")
                onClicked: page.section=4
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: ui.borderColor }
        Timer {
            interval: 3000; repeat: true; triggeredOnStart: true
            running: page.visible && page.section===4
            onTriggered: bridge.agentSessions("","")
        }
        RowLayout {
            visible: page.section===4; Layout.fillWidth: true
            LabelText { text: ui.t("Очередь переводов"); Layout.fillWidth: true; font.bold: true; font.pixelSize: 17 }
            ConnectionPageButton {
                objectName: "openAgentPreferences"; text: ui.t("Настройки")+" MCP"
                Layout.preferredWidth: 188; Layout.preferredHeight: 36
                onClicked: prefs.open()
            }
        }
        Panel {
            visible: page.section===4; Layout.fillWidth: true; Layout.fillHeight: true
            LabelText {
                anchors.centerIn: parent; visible: !(s.agentSessions||[]).length
                text: s.sessionLoading?ui.t("Подготовка…"):ui.t("Создайте очередь через MCP") + "    translation_session_create"
                color: ui.muted
            }
            ListView {
                anchors.fill: parent; anchors.margins: 16; clip: true; spacing: 10
                model: s.agentSessions||[]
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    id: job
                    property var row: modelData
                    width: ListView.view.width-12; height: 176; radius: 8; color: ui.ghost
                    property var states: ({preview:"Предпросмотр",running:"Выполняется",paused:"Приостановлено",complete:"Готово",reviewed:"Входящие MCP",applied:"Применено",written:"Запись завершена."})
                    Column {
                        anchors.left: parent.left; anchors.right: action.left; anchors.margins: 14
                        anchors.verticalCenter: parent.verticalCenter; spacing: 7
                        LabelText {
                            width: parent.width; maximumLineCount: 1; elide: Text.ElideRight; font.bold: true
                            text: (job.row.model||"MCP")+"      "+ui.t(job.states[job.row.state])+
                                  ((job.row.state==="applied"||job.row.state==="written")?"  "+ui.num(job.row.applied)+" / "+ui.num(job.row.local+job.row.outbound):
                                   job.row.finish==="write"?"  →  "+ui.t("Записать в игру"):job.row.finish==="apply"?"  →  "+ui.t("Применить"):"")+"      "+job.row.session_id.slice(0,8)
                        }
                        LabelText {
                            width: parent.width; maximumLineCount: 1; elide: Text.ElideRight
                            text: ui.t("Обработано")+"  "+ui.num(job.row.done)+" / "+ui.num(job.row.outbound)+
                                  "     "+ui.t("Готовые совпадения")+"  "+ui.num(job.row.local+job.row.done-job.row.finished)+
                                  "     "+ui.t("Запросы")+"  "+ui.num(job.row.batches)
                        }
                        Rectangle {
                            width: parent.width; height: 5; radius: 3; color: ui.borderColor
                            Rectangle { height: parent.height; radius: 3; color: ui.green
                                width: parent.width*(job.row.outbound?job.row.done/job.row.outbound:1) }
                        }
                        LabelText {
                            color: ui.muted
                            width: parent.width; maximumLineCount: 1; elide: Text.ElideRight
                            text: ui.t("Лимит")+"  "+job.row.workers+" × "+ui.num(job.row.size)+
                                  "     "+ui.t("Ожидают повтора")+"  "+ui.num(job.row.pending_retries)+
                                  (job.row.chars_per_worker_second?"     "+ui.num(Math.round(job.row.chars_per_worker_second))+" "+ui.t("символов")+"/s":"")+
                                  (job.row.eta_seconds && job.row.state==="running"?"     ETA  ≈ "+Math.ceil(job.row.eta_seconds/60)+" min":"")
                        }
                        LabelText {
                            color: ui.muted; width: parent.width; maximumLineCount: 1; elide: Text.ElideRight
                            text: ui.t("Одновременных запросов")+"  "+job.row.active+" / "+job.row.effective_limit+
                                  (job.row.active?"     "+ui.t("Самый долгий запрос")+"  "+Math.floor(job.row.oldest_seconds/60)+":"+String(job.row.oldest_seconds%60).padStart(2,"0"):"")+
                                  (job.row.cooldown>Date.now()/1000?"     "+ui.t("Пауза")+" "+Math.ceil(job.row.cooldown-Date.now()/1000)+" s":"")
                        }
                        LabelText {
                            color: ui.muted; width: parent.width; maximumLineCount: 1; elide: Text.ElideRight
                            text: ui.t("Неудачные попытки по строкам за всё время")+"  "+ui.num(job.row.errors)+
                                  (job.row.input_tokens+job.row.output_tokens?"     tokens  "+ui.num(job.row.input_tokens+job.row.output_tokens):"")
                        }
                    }
                    ConnectionPageButton {
                        id: action
                        objectName: "translationQueueAction"
                        anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
                        width: 150; height: 38; visible: job.row.state!=="preview" && job.row.state!=="applied" && job.row.state!=="written"
                        enabled: !s.sessionLoading
                        text: ui.t(job.row.state==="running"?"Приостановить":job.row.state==="paused"?"Продолжить":job.row.finish==="write"?"Записать в игру":job.row.finish==="apply"?"Применить":"Входящие MCP")
                        onClicked: job.row.state==="reviewed"?ui.cmd("inbox"):bridge.agentSessions(job.row.session_id,
                            job.row.state==="running"?"pause":job.row.state==="paused"?"resume":(job.row.finish==="apply"||job.row.finish==="write")?"apply":"review")
                    }
                }
            }
        }
        RowLayout {
            visible: page.section===0
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 16
            Panel {
                Layout.preferredWidth: page.width*0.35; Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 20; spacing: 10
                    LabelText { text: ui.t("Сервер менеджера"); font.bold: true; font.pixelSize: 17 }
                    Repeater {
                        model: [[ui.t("Клиент"),ui.t("Нет данных")],[ui.t("Версия сервера"),s.version],
                                [ui.t("Транспорт"),"stdio"],[ui.t("Профиль"),s.gameName],
                                [ui.t("Интерфейс"),ui.t("Открыт")],[ui.t("Индекс"),ui.progress.ready+" / "+ui.progress.found],
                                [ui.t("Инструменты"),(cfg.tools||[]).length],[ui.t("Локальная проверка"),
                                 ui.t(s.mcpChecking?"Проверка…":s.mcpReady?"Пройдена":"Не подтверждена")]]
                        Item {
                            Layout.fillWidth: true; Layout.fillHeight: true; Layout.maximumHeight: 53
                            LabelText { width: parent.width*0.43; anchors.verticalCenter: parent.verticalCenter; text: modelData[0]; color: ui.muted }
                            LabelText { x: parent.width*0.44; width: parent.width-x; anchors.verticalCenter: parent.verticalCenter; text: modelData[1]||"—" }
                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: ui.borderColor }
                        }
                    }
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: notice.implicitHeight+24
                        color: ui.ghost; radius: 8
                        LabelText {
                            id: notice; anchors.centerIn: parent; width: parent.width-28
                            color: s.mcpReady ? ui.green : ui.amber
                            text: ui.t(s.mcpReady?"Локальный сервер ответил. Подключение внешнего клиента проверьте отдельно.":"Скопируйте конфигурацию и добавьте её в выбранный клиент.")
                        }
                    }
                    LabelText { text: ui.t("Что проверяется"); font.bold: true }
                    LabelText {
                        Layout.fillWidth: true; color: ui.muted
                        text: ui.t("Запуск локального процесса, версия, список инструментов и чтение библиотеки выбранной игры. Проверка не расходует квоту провайдера.")
                    }
                    LabelText { Layout.fillWidth: true; text: s.message; color: ui.blue; maximumLineCount: 3; elide: Text.ElideRight }
                    Item { Layout.fillHeight: true }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; spacing: 16
                Example {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredHeight: 410
                    title: ui.t("Конфигурация клиента"); value: cfg.json||""
                    copyLabel: ui.t("Скопировать конфигурацию MCP")
                }
                Example {
                    Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredHeight: 460
                    title: ui.t("Промпт для агента"); prompt: true; value: (page.english?cfg.english:cfg.prompt)||""
                    copyLabel: ui.t("Скопировать промпт для агента")
                }
            }
        }
        Panel {
            visible: page.section===1 || page.section===2; Layout.fillWidth: true; Layout.fillHeight: true
            ListView {
                anchors.fill: parent; anchors.margins: 20; clip: true
                model: page.section===1 ? cfg.tools||[] : [
                    {name:ui.t("Доступ"), description:ui.t("Агент может читать строки, готовить планы и возвращать переводы во входящие на 24 часа. Создание черновиков, применение и запись подтверждаются в LexLoom.")},
                    {name:ui.t("Последнее сообщение приложения"), description:s.message||"—"}]
                delegate: Column {
                    width: ListView.view.width; spacing: 6; bottomPadding: 18
                    LabelText { text: modelData.name; font.bold: true }
                    LabelText { width: parent.width; text: modelData.description; color: ui.muted }
                }
                ScrollBar.vertical: ScrollBar {}
            }
        }
        Panel {
            visible: page.section===3; Layout.fillWidth: true; Layout.fillHeight: true
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 22; spacing: 16
                RowLayout {
                    LabelText { text: ui.t("Запросы на публикацию"); font.pixelSize: 18; font.bold: true; Layout.fillWidth: true }
                    ConnectionPageButton {
                        Layout.preferredHeight: 36; Layout.preferredWidth: 170; symbol: "plug"
                        text: ui.t(steamAccount.data.connected || workshopAccount.data.connected?"Аккаунт Steam":"Войти в Steam")
                        onClicked: ui.showSteam()
                    }
                    ConnectionPageButton {
                        Layout.preferredHeight: 36; Layout.preferredWidth: 140; symbol: "refresh"
                        text: ui.t("Обновить"); enabled: !s.workshopLoading; onClicked: bridge.workshopQueue("")
                    }
                }
                LabelText {
                    Layout.fillWidth: true; color: ui.muted
                    text: ui.t("Агент может подготовить запрос на 30 минут. Проверьте текст, видимость и аккаунт перед отправкой.")
                }
                LabelText { Layout.fillWidth: true; visible: !!s.message; color: ui.amber; text: s.message }
                ListView {
                    id: queue; Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 8
                    model: s.workshopRequests || []
                    LabelText { visible: !queue.count; anchors.centerIn: parent; color: ui.muted
                        text: ui.t(s.workshopLoading?"Загрузка…":"Нет ожидающих запросов Workshop") }
                    delegate: Rectangle {
                        required property var modelData
                        width: queue.width-12; height: 84; radius: 10; color: ui.ghost
                        RowLayout {
                            anchors.fill: parent; anchors.margins: 16; spacing: 12
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 6
                                LabelText { Layout.fillWidth: true; maximumLineCount: 1; elide: Text.ElideRight
                                    text: modelData.title; font.bold: true }
                                LabelText { Layout.fillWidth: true; color: ui.muted; maximumLineCount: 1; elide: Text.ElideRight
                                    text: modelData.name+"    "+modelData.client+"    "+ui.t("до")+" "+
                                          Qt.formatTime(new Date(modelData.expires*1000),"hh:mm") }
                            }
                            ConnectionPageButton { Layout.preferredHeight: 36; Layout.preferredWidth: 122
                                text: ui.t("Отклонить"); enabled: !s.workshopLoading
                                onClicked: bridge.workshopQueue(modelData.request_id) }
                            ConnectionPageButton { Layout.preferredHeight: 36; Layout.preferredWidth: 160; primary: true
                                text: ui.t("Проверить"); enabled: !s.workshopLoading
                                onClicked: bridge.reviewWorkshop(modelData.request_id) }
                        }
                    }
                    ScrollBar.vertical: ScrollBar {}
                }
            }
        }
    }
}
