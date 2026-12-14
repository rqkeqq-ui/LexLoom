import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Item {
    id: page
    objectName: "apiPage"
    required property var ui
    property var dataModel: preferences.data
    property var current: dataModel.providers.find(p=>p.id===dataModel.current)||({})
    property bool chat: current.id==="chatgpt"
    property bool openai: current.id==="openai"
    property bool confirmRemoval: false
    property bool confirmBinding: false
    readonly property bool addressSaved: !openai || server.text.trim().replace(/\/+$/, "") === (dataModel.url || "").replace(/\/+$/, "")
    property bool confirmLogout: false
    property string selected: dataModel.current
    readonly property var groupTitles: [ui.t("Бесплатные переводчики"),ui.t("Переводчики с API"),
                                        ui.t("LLM через API"),ui.t("Подписка ChatGPT")]
    readonly property var matching: dataModel.providers.filter(p=>
        (p.title+" "+p.id+" "+groupTitles[p.group]).toLowerCase().includes(query.text.trim().toLowerCase()))
    readonly property int groupCount: groupTitles.filter((title,i)=>matching.some(p=>p.group===i)).length

    function populate() {
        secret.clear()
        server.text=dataModel.url||""
        modelName.text=dataModel.model||""
        folder.text=dataModel.folder||""
        preset.currentIndex=Math.max(0,dataModel.presets.findIndex(p=>p.id===dataModel.preset))
        confirmRemoval=false
        confirmBinding=false
        confirmLogout=false
    }
    function commit(primary) {
        preferences.saveProvider(selected,server.text,modelName.text,folder.text,primary)
    }
    onSelectedChanged: if (secret) populate()
    onVisibleChanged: {
        if (!visible) { secret.clear(); confirmRemoval=false; confirmBinding=false; confirmLogout=false }
        else if (!selected) preferences.selectProvider(ui.s.provider)
    }
    Component.onCompleted: {
        if (visible && !selected) preferences.selectProvider(ui.s.provider)
        populate()
    }
    component Caption: Text {
        font.family: "Segoe UI"; font.pixelSize: 14; color: page.ui.ink
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText
    }
    component Heading: Caption { font.bold: true; font.pixelSize: 17 }
    component Note: Caption { font.pixelSize: 13; color: page.ui.muted; Layout.fillWidth: true; wrapMode: Text.Wrap }
    component Card: Rectangle { radius: 12; color: page.ui.panel; border.color: page.ui.borderColor }
    component ApiPageButton: ControlButton { ui: page.ui; Layout.preferredHeight: 36; Layout.preferredWidth: 158 }
    component Edit: FormField { skin: page.ui; Layout.fillWidth: true }
    component Select: Choice { skin: page.ui; Layout.fillWidth: true }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 20; spacing: 13
        RowLayout {
            Layout.fillWidth: true
            Column {
                Layout.fillWidth: true; spacing: 6
                Heading { text: ui.t("Настройка API"); font.pixelSize: 23 }
                Caption { text: ui.t("Для быстрого перевода используется основной переводчик."); color: ui.muted }
            }
            ApiPageButton {
                Layout.preferredWidth: 230; Layout.preferredHeight: 40
                primary: true; enabled: !!page.selected && !dataModel.checking
                text: ui.t(ui.s.provider===page.selected?"Сохранить настройки":"Сделать основным")
                onClicked: page.commit(true)
            }
        }
        RowLayout {
            ApiPageButton { flat: true; chosen: true; text: ui.t("Основной профиль"); enabled: true
                onClicked: preferences.selectProvider(ui.s.provider) }
            Caption { text: (dataModel.providers.find(p=>p.id===ui.s.provider)||{}).title||ui.s.provider; font.weight: Font.DemiBold }
            Item { Layout.fillWidth: true }
            Caption { text: ui.t("Модель"); color: ui.muted; visible: !!dataModel.model && page.selected===ui.s.provider }
            Caption { text: dataModel.model||""; visible: page.selected===ui.s.provider }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: ui.borderColor }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; spacing: 16
            Card {
                Layout.preferredWidth: Math.min(405, page.width*0.285); Layout.fillHeight: true
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 16; spacing: 15
                    Heading { text: ui.t("Подключения") }
                    ClearableSearch { id: query; objectName: "apiQuery"; clearName: "clearApiQuery"; skin: ui
                        Layout.fillWidth: true; placeholderText: ui.t("Название или тип") }
                    ListView {
                        id: providers; objectName: "apiProviders"
                        Layout.fillHeight: true; Layout.fillWidth: true; clip: true; spacing: 8
                        model: page.matching
                        section.property: "group"
                        section.delegate: Caption {
                            required property string section
                            width: providers.width-6; height: 32; font.pixelSize: 14; font.weight: Font.DemiBold
                            color: ui.blue; text: page.groupTitles[Number(section)]
                        }
                        Caption { anchors.centerIn: parent; visible: !providers.count; text: ui.t("Нет совпадений"); color: ui.muted }
                        ScrollBar.vertical: ScrollBar {}
                        delegate: AbstractButton {
                            id: service
                            required property var modelData
                            property bool selected: page.selected===modelData.id
                            width: providers.width-6; height: 64; hoverEnabled: true
                            Accessible.name: modelData.title
                            onClicked: if(!selected) preferences.selectProvider(modelData.id)
                            background: Rectangle { radius: 9; color: service.selected?ui.active:service.hovered?ui.strip:ui.ghost }
                            Column {
                                x: 14; width: parent.width-42; anchors.verticalCenter: parent.verticalCenter; spacing: 8
                                Caption {
                                    width: parent.width; text: ui.providerTitle(service.modelData.id)
                                    color: service.selected?ui.blue:ui.ink; font.weight: Font.DemiBold; font.pixelSize: 15
                                }
                                Caption {
                                    width: parent.width; font.pixelSize: 12
                                    text: (service.modelData.id===ui.s.provider?"✓  "+ui.t("Основной")+"    ":"")+
                                          ui.t(service.modelData.id==="chatgpt"?"Подписка":service.modelData.llm?"LLM через API":service.modelData.key?"Ключ API":"Без ключа")
                                    color: service.modelData.id===ui.s.provider?ui.green:ui.muted
                                }
                            }
                            Caption { anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                                font.pixelSize: 22; text: "›"; color: service.selected?ui.blue:ui.muted }
                        }
                    }
                }
            }
            ScrollView {
                id: scroll
                Layout.fillHeight: true; Layout.fillWidth: true; clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: scroll.availableWidth-8; spacing: 16
                    Card {
                        Layout.fillWidth: true; implicitHeight: setup.implicitHeight+44
                        ColumnLayout {
                            id: setup
                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                            anchors.margins: 22; spacing: 13
                            RowLayout {
                                Heading { Layout.fillWidth: true; text: page.current.title||"" }
                                Caption {
                                    text: !page.addressSaved?ui.t("Сохраните адрес"):dataModel.checking?ui.t("Подождите…"):page.chat?ui.t(dataModel.saved?"Вход выполнен":"Нет входа"):
                                        page.current.key?ui.t(dataModel.saved?"Ключ сохранён":"Нет ключа"):ui.t("Без ключа")
                                    color: dataModel.checking?ui.muted:dataModel.saved||(!page.chat&&!page.current.key)?ui.green:ui.amber
                                }
                            }
                            Note { visible: page.openai; text: ui.t("Сервис OpenAI-совместимого API") }
                            Select {
                                id: preset; visible: page.openai
                                model: dataModel.presets.map(p=>p.title)
                                onActivated: {
                                    let p=dataModel.presets[currentIndex]
                                    if (p.id!=="custom") { server.text=p.base_url; modelName.text=p.model }
                                }
                            }
                            Note { visible: page.openai; text: ui.t("Адрес сервера") }
                            Edit {
                                id: server; objectName: "apiEndpoint"
                                visible: page.openai; placeholderText: "https://api.openai.com/v1"
                                onTextChanged: {
                                    if (secret) secret.clear()
                                    page.confirmRemoval = false
                                    page.confirmBinding = false
                                }
                            }
                            Note {
                                visible: page.openai
                                text: ui.t("У каждого адреса свой ключ. Сначала сохраните адрес, затем добавьте ключ.")
                            }
                            Note {
                                visible: page.openai && dataModel.legacy && page.addressSaved
                                text: ui.t("Прежний ключ пока не используется. Привязать его только к этому адресу?") +
                                      "\n" + (dataModel.url || "https://api.openai.com/v1")
                            }
                            ApiPageButton {
                                objectName: "bindLegacyKey"
                                visible: page.openai && dataModel.legacy
                                enabled: page.addressSaved && !dataModel.checking
                                Layout.preferredWidth: 250
                                text: ui.t(page.confirmBinding?"Подтвердить привязку":"Привязать прежний ключ")
                                onClicked: {
                                    if (page.confirmBinding) preferences.keyAction(page.selected,"bind","")
                                    page.confirmBinding = !page.confirmBinding
                                }
                            }
                            ColumnLayout {
                                visible: page.chat; Layout.fillWidth: true
                                Select {
                                    visible: dataModel.accounts.length>0
                                    model: dataModel.accounts.map(a=>a.title)
                                    currentIndex: dataModel.accounts.findIndex(a=>a.id===dataModel.account)
                                    onActivated: preferences.accountAction("switch",dataModel.accounts[currentIndex].id)
                                }
                                Note { text: ui.t("Вход откроется в браузере. Перевод расходует лимиты подписки.") }
                                RowLayout {
                                    ApiPageButton { text: ui.t(dataModel.login?"Отменить вход":"Войти через ChatGPT")
                                        enabled: !!dataModel.login||!dataModel.checking
                                        onClicked: preferences.accountAction(dataModel.login?"cancel":"login",dataModel.account) }
                                    ApiPageButton { visible: !!dataModel.saved; text: ui.t(page.confirmLogout?"Подтвердить выход":"Выйти")
                                        enabled: !dataModel.checking
                                        onClicked: { if(page.confirmLogout) preferences.accountAction("logout",dataModel.account); page.confirmLogout=!page.confirmLogout } }
                                }
                            }
                            Note { visible: !!page.current.llm; text: ui.t("Модель") }
                            RowLayout {
                                visible: !!page.current.llm; Layout.fillWidth: true
                                Edit { id: modelName; placeholderText: ui.t("По умолчанию") }
                                Select { visible: page.addressSaved && dataModel.models.length>0; model: dataModel.models
                                    onActivated: modelName.text=currentText }
                                ApiPageButton {
                                    visible: page.openai||page.chat; text: ui.t("Загрузить модели")
                                    enabled: !dataModel.checking && page.addressSaved
                                    onClicked: preferences.loadModels()
                                }
                            }
                            Note { visible: page.selected==="yandex"; text: "Yandex folder ID" }
                            Edit { id: folder; visible: page.selected==="yandex" }
                            Note { visible: !!page.current.key; text: ui.t("Ключ API") }
                            RowLayout {
                                visible: !!page.current.key; Layout.fillWidth: true; enabled: page.addressSaved
                                Edit {
                                    id: secret; echoMode: TextInput.Password; placeholderText: ui.t("Введите новый ключ")
                                    inputMethodHints: Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                                }
                                ApiPageButton { text: ui.t("Сохранить ключ"); enabled: !dataModel.checking && !!secret.text.trim()
                                    onClicked: { preferences.keyAction(page.selected,"store",secret.text); secret.clear() } }
                                ApiPageButton { Layout.preferredWidth: 125; text: ui.t(page.confirmRemoval?"Подтвердить":"Удалить")
                                    enabled: !dataModel.checking && !!dataModel.saved
                                    onClicked: { if(page.confirmRemoval) preferences.keyAction(page.selected,"remove",""); page.confirmRemoval=!page.confirmRemoval } }
                            }
                            Note { visible: !!page.current.key; text: ui.t("Ключ хранится в системном хранилище учётных данных.") }
                            Note { visible: !page.current.key && !page.chat; text: ui.t("Этому переводчику не нужен ключ. При запуске исходный текст будет передан сервису.") }
                            Rectangle { Layout.fillWidth: true; height: 1; color: ui.borderColor }
                            RowLayout {
                                ApiPageButton { primary: true; text: ui.t("Сохранить"); visible: !!page.current.llm || page.selected==="yandex"
                                    enabled: !dataModel.checking; onClicked: page.commit(false) }
                                Note { text: dataModel.notice; color: ui.blue }
                            }
                        }
                    }
                    Card {
                        Layout.fillWidth: true; implicitHeight: limits.implicitHeight+44
                        ColumnLayout {
                            id: limits; anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                            anchors.margins: 22; spacing: 18
                            Heading { text: ui.t("Возможности и ограничения") }
                            Repeater {
                                model: [[ui.t("Строк на запрос"),String(page.current.batch||"—")],
                                        [ui.t("Инструкции модели"),ui.t(page.current.llm?"Поддерживаются":"Недоступны")],
                                        [ui.t("Оставшийся лимит"),ui.t("Нет данных")]]
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Caption { Layout.fillWidth: true; text: modelData[0]; color: ui.muted }
                                    Caption { Layout.preferredWidth: parent.width*0.4; text: modelData[1] }
                                }
                            }
                            ApiPageButton { text: ui.t("Настройки"); onClicked: ui.cmd("settings") }
                        }
                    }
                }
            }
        }
    }
}
