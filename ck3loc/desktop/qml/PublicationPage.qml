import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Rectangle {
    id: view
    required property var ui
    property var form: ui.s.publication
    property var pages: ({})
    property string lang: ""
    property bool useArt: true
    property bool requireOriginal: true
    property var versionSelection: form.versions||[]
    readonly property var labels: (form.signatures||{})[lang]||[]
    property bool rights: false
    property bool approved: false
    property bool submitting: false
    property bool retired: false
    function manage() {
        approved=false
        workshopAccount.managePublication(itemId.text, requireOriginal, versionSelection)
    }
    Connections {
        target: workshopAccount
        function onPublicationUpdated(item, value) {
            if (item!==itemId.text) return
            approved=false
            if (value==="deleted") {
                retired=true
                itemId.text=""
                step=0
            } else access.currentIndex=["private","unlisted","friends","public"].indexOf(value)
        }
    }
    onFormChanged: if (submitting && !ui.s.busy && form.id) itemId.text=form.id
    property var steam: steamAccount.data
    onSteamChanged: approved=false
    property int step: 0
    property int previousStep: 0
    property int returnStep: 0
    readonly property bool workshop: ui.s.game==="ck3"
    readonly property bool requested: !!form.request
    function reviewSteam() {
        sync()
        returnStep=step
        if (step!==2) rights=false
        approved=false
        step=4
    }
    onStepChanged: scroll.contentItem.contentY=0
    property string picture: useArt ? form.cover||"" : ""
    color: "#550e1523"
    MouseArea { anchors.fill: parent }
    function sync() {
        if (lang) pages[lang]={title:titleField.text,text:body.text,cursor:body.cursorPosition}
    }
    function switchPage(code) {
        sync()
        if (!pages[code]) pages[code]={title:pages[form.language].title,text:"",cursor:0}
        lang=code
        titleField.text=pages[code].title
        body.text=pages[code].text
        body.cursorPosition=Math.min(body.length,pages[code].cursor)
    }
    function save(build) {
        sync()
        bridge.savePublication(pages,lang,itemId.text,useArt,build,requireOriginal,versionSelection)
    }
    function copyPage() {
        clipboard.text=titleField.text+"\n\n"+bridge.credited(body.text,lang)
        clipboard.selectAll(); clipboard.copy(); clipboard.deselect()
    }
    Component.onCompleted: {
        pages=JSON.parse(JSON.stringify(form.pages))
        itemId.text=form.id||""
        useArt=requested?form.includeCover:true
        requireOriginal=form.requireOriginal!==false
        if ([2,3,1,0].includes(form.visibility)) access.currentIndex=[2,3,1,0].indexOf(form.visibility)
        switchPage(form.language)
        if (requested) {
            step=4
            access.currentIndex=[2,3,1,0].indexOf(form.access)
        }
    }
    TextEdit { id: clipboard; visible: false; textFormat: TextEdit.PlainText }
    component Caption: Text {
        color: view.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; verticalAlignment: Text.AlignVCenter
        wrapMode: Text.Wrap
    }
    component Note: Caption { color: view.ui.muted; Layout.fillWidth: true; font.pixelSize: 13 }
    component Heading: Caption { font.weight: Font.DemiBold; font.pixelSize: 16 }
    component Btn: ControlButton { ui: view.ui; Layout.preferredHeight: 36; Layout.preferredWidth: 154 }
    component Rule: Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: view.ui.borderColor }
    component CreditLinks: Column {
        spacing: 5
        width: parent.width
        Repeater {
            model: view.labels.slice(0,ui.communityAvailable?2:1)
            Caption {
                required property int index
                required property string modelData
                width: parent.width
                textFormat: Text.StyledText
                text: index===0 ? modelData.replace("LexLoom",'<a href="project"><b>LexLoom</b></a>') :
                    modelData+' — <a href="database"><b>Community Database</b></a>'
                color: ui.ink; linkColor: ui.blue; font.pixelSize: 13
                onLinkActivated: link => Qt.openUrlExternally(link==="project"?view.form.repository:view.form.database)
            }
        }
    }
    Popup {
        id: versionsPopup
        anchors.centerIn:Overlay.overlay; width:Math.min(view.width-32,498); height:Math.min(view.height-54,536)
        padding:20; modal:true; focus:true
        background:Rectangle { color:ui.panel; border.color:ui.borderColor; radius:14 }
        contentItem:ColumnLayout {
            id:versions; objectName:"versionPanel"; spacing:10
            readonly property var selection:view.versionSelection
            readonly property var choices:(form.versionOptions||[]).concat(selection.filter(v=>!(form.versionOptions||[]).includes(v)))
            function toggle(value) {
                view.versionSelection=selection.includes(value)?selection.filter(v=>v!==value):selection.concat([value])
            }
            Heading { text:ui.t("Поддерживаемые версии игры") }
            Note { text:ui.t("При совместимом сеансе Steam LexLoom автоматически применит выбранные зависимости и метки, а также добавит кадр при наличии.") }
            RowLayout {
                Btn { objectName:"allVersions"; text:ui.t("Выбрать все"); Layout.fillWidth:true
                    onClicked:view.versionSelection=versions.choices.slice() }
                Btn { objectName:"clearVersions"; text:ui.t("Снять все"); Layout.fillWidth:true
                    onClicked:view.versionSelection=[] }
            }
            ListView {
                Layout.fillWidth:true; Layout.fillHeight:true; clip:true; spacing:3; model:versions.choices
                ScrollBar.vertical:ScrollBar {}
                delegate:ControlButton {
                    required property string modelData
                    ui:view.ui; width:ListView.view.width-12; height:36
                    chosen:versions.selection.includes(modelData); flat:true
                    text:(chosen?"☑   ":"☐   ")+modelData; onClicked:versions.toggle(modelData)
                }
            }
            RowLayout {
                Btn { text:ui.t(form.fetchingTags?"Загрузка…":"Обновить из Steam"); symbol:"refresh"; Layout.fillWidth:true
                    enabled:!form.fetchingTags; onClicked:bridge.refreshWorkshopVersions() }
                Btn { text:ui.t("Готово"); primary:true; Layout.fillWidth:true; onClicked:versionsPopup.close() }
            }
        }
    }
    Rectangle {
        id: panel; objectName: "publicationPanel"; anchors.centerIn: parent
        width: Math.min(view.width-24,step===1?832:step===2?618:920)
        height: Math.min(view.height-24,step===2?464:step===1?790:726)
        radius: 16; color: ui.panel; border.color: ui.borderColor
        ColumnLayout {
            anchors.fill: parent; anchors.margins: 22; spacing: 14
            RowLayout {
                Layout.fillWidth: true; spacing: 14
                Rectangle {
                    color: ui.active; implicitWidth: 40; implicitHeight: 40; radius: 10
                    Impl.IconImage { color: ui.blue; anchors.centerIn: parent; source: ui.ico(step===1?"lines":"export"); width: 18; height: 18 }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 4
                    Heading { font.pixelSize: 20; text: ui.t(["Подготовка публикации","Предпросмотр публикации","Проверка прав","Обложка русификатора","Отправка в Steam Workshop"][step]) }
                    Note { text: ui.s.name+"    "+ui.s.active+"    "+ui.languageTitle(ui.s.source)+"  →  "+ui.languageTitle(ui.s.target)
                           maximumLineCount: 1; elide: Text.ElideRight }
                }
                Btn { objectName: "managePublication"; visible: view.workshop && !retired && !!form.id && !form.saveFailed && ((step<3 && !requested) || (step===4 && !!form.sentItem))
                    Layout.preferredWidth: 180; enabled: !ui.s.busy && itemId.text===form.id
                    text: ui.t("Управление в Workshop"); onClicked: view.manage() }
                Btn { objectName: "steamShortcut"; visible: view.workshop && step<3
                    symbol: "plug"; text: steam.connected?"Steam    "+steam.account:ui.t("Войти в Steam")
                    enabled: !ui.s.busy; onClicked: ui.showSteam() }
                Btn { text: "×"; flat: true; size: 20; Layout.preferredWidth: 36; enabled: !ui.s.busy || ui.s.uploading; onClicked: ui.cmd("home") }
            }
            Note { visible: retired; text: ui.t("Публикация удалена из Workshop. Локальные переводы сохранены.") }
            Rule {}
            ScrollView {
                id: scroll; Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                contentWidth: availableWidth
                ColumnLayout {
                    width: scroll.availableWidth-8; spacing: 15
                    RowLayout {
                        visible: step<2; Layout.fillWidth: true; spacing: 25
                        ColumnLayout {
                            Layout.preferredWidth: 230; Layout.maximumWidth: 230; Layout.alignment: Qt.AlignTop; spacing: 5
                            Heading { text: ui.t("Обложка"); visible: step===0 }
                            Rectangle {
                                Layout.fillWidth: true; implicitHeight: step===0?156:160; radius: 10; color: ui.ghost
                                Image { anchors.fill: parent; source: view.picture; fillMode: Image.PreserveAspectFit; mipmap: true; cache: false }
                                Caption { visible: !view.picture; anchors.centerIn: parent; text: ui.t("Без обложки"); color: ui.muted }
                                MouseArea { anchors.fill: parent; enabled: !!view.picture; onClicked: { previousStep=step; step=3 } }
                            }
                            Note { visible: step===0 && !form.gallery; text: ui.t("Нет исходной иллюстрации. Для Steam добавьте обложку в мод.") }
                            Btn { objectName: "inspectArtwork"; visible: !!form.gallery && step===0; Layout.fillWidth: true; symbol: "link"; text: ui.t("Рассмотреть обложку")
                                  onClicked: { previousStep=0; step=3 } }
                            Heading { visible:step===0 && workshop; text:ui.t("Зависимости") }
                            Btn { objectName:"originalDependency"; visible: step===0; Layout.fillWidth: true; chosen: requireOriginal
                                  text: (requireOriginal?"☑   ":"☐   ")+ui.t("Зависимость от оригинала")
                                  onClicked:requireOriginal=!requireOriginal }
                            Btn { objectName:"chooseVersions"; visible:step===0 && workshop && !requested; Layout.fillWidth:true
                                text:ui.t("Версии игры")+"    "+versionSelection.length; symbol:"settings"; onClicked:versionsPopup.open() }
                            Rule { visible: step===0 }
                            Note { visible: step===0; text: ui.t("Язык перевода") }
                            Heading { visible: step===0; color: ui.blue; text: ui.languageTitle(ui.s.target) }
                            Note { visible: step===0; text: ui.t("Собственные строки") }
                            Heading { visible: step===0; text: ui.num(form.owned)+" "+ui.t("из")+" "+ui.num(form.total) }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.alignment: Qt.AlignTop; spacing: 10
                            Heading { text: ui.t("Язык страницы Workshop") }
                            RowLayout {
                                Btn { objectName: "page_ru"; Layout.preferredWidth: 110; chosen: lang==="ru"; text: "Русский"; onClicked: switchPage("ru") }
                                Btn { objectName: "page_en"; Layout.preferredWidth: 110; chosen: lang==="en"; text: "English"; onClicked: switchPage("en") }
                                Choice {
                                    skin: ui; Layout.fillWidth: true
                                    property var codes: Object.keys(form.languages||{}).filter(k=>k!=="ru"&&k!=="en")
                                    model: codes.map(k=>form.languages[k]); displayText: codes.includes(lang)?form.languages[lang]:ui.t("+ Добавить язык")
                                    onActivated: switchPage(codes[currentIndex])
                                }
                            }
                            Note { visible: step===0; text: ui.t("Название") }
                            FormField { id: titleField; visible: step===0; Layout.fillWidth: true; skin: ui; maximumLength: 180 }
                            Note { visible: step===0; text: ui.t("Описание") }
                            ScrollView {
                                visible: step===0; Layout.fillWidth: true; Layout.preferredHeight: 154; clip: true
                                TextArea {
                                    id: body; objectName: "publicationBody"; color: ui.ink; font.pixelSize: 14
                                    textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap; selectByMouse: true; padding: 10
                                    background: Rectangle { radius: 8; color: ui.panel; border.color: body.activeFocus?ui.accent:ui.borderColor }
                                }
                            }
                            FormField {
                                id: itemId; skin: ui; visible: step===0; Layout.fillWidth: true
                                placeholderText: ui.t("ID своей публикации для обновления (необязательно)")
                                maximumLength: 20; validator: RegularExpressionValidator { regularExpression: /[0-9]{0,20}/ }
                            }
                            Note { visible:ui.communityAvailable && workshop && step<2; text:"Translation    Community Database    "+(form.metadata?.database||"—") }
                            Note { visible:workshop && step<2; text:ui.t("База нужна LexLoom. Не включайте её в плейсет.") }
                            Note { visible:workshop && step<2 && requireOriginal && !form.metadata?.original
                                text:ui.t("У оригинала нет Workshop ID") }
                            Heading { visible: step===1; Layout.fillWidth: true; text: titleField.text }
                            Note { objectName:"selectedVersions"; visible:step===1 && versionSelection.length>0
                                text:ui.t("Поддерживаемые версии игры")+"    "+versionSelection.join(", ") }
                            Note { visible: step===1; text: ui.t("Собственные строки")+"    "+ui.num(form.owned)+"    "+ui.t(requireOriginal?"С зависимостью от оригинала":"Без зависимости от оригинала") }
                            Note { visible: step===1; text: ui.t("Оригинал")+"    "+ui.s.name+"    "+ui.s.active }
                            Rectangle {
                                visible: step===0; Layout.fillWidth: true; implicitHeight: 104; radius: 9; color: ui.active
                                Column {
                                    x: 13; width: parent.width-26; anchors.verticalCenter: parent.verticalCenter; spacing: 5
                                    Caption { text: ui.t("Добавится в конце описания автоматически"); font.pixelSize: 12; color: ui.muted }
                                    CreditLinks {}
                                }
                            }
                        }
                    }
                    ColumnLayout {
                        visible: step===1; Layout.fillWidth: true; spacing: 14
                        Rule {}
                        Caption { Layout.fillWidth: true; text: body.text }
                        CreditLinks { Layout.fillWidth:true; Layout.preferredWidth:1 }
                        RowLayout {
                            Btn { text: ui.t("Скопировать текст"); onClicked: copyPage() }
                            Btn { objectName: "checkRights"; text: ui.t("Проверить права"); onClicked: { rights=false; step=2 } }
                        }
                        Note { text: ui.t("Черновики и пакеты остаются на этом компьютере. Подписки и игровые файлы не изменятся.") }
                    }
                    ColumnLayout {
                        visible: step===2; Layout.fillWidth: true; spacing: 18
                        Heading { text: ui.t("Что нужно проверить") }
                        Caption { Layout.fillWidth: true; text: ui.t("Убедитесь, что авторы разрешили публикацию перевода, описания и обложки. Ссылка на оригинал сама по себе не даёт разрешения. Если сомневаетесь, сохраните черновик.") }
                        Btn { objectName: "confirmRights"; Layout.fillWidth: true; chosen: rights; text: (rights?"☑   ":"☐   ")+ui.t("Я могу публиковать эти материалы в Steam"); onClicked: rights=!rights }
                        Note { text: ui.t("«Собрать пакет» сохранит файлы локально. Отправка через SteamCMD подтверждается отдельно.") }
                    }
                    ColumnLayout {
                        visible: step===4; Layout.fillWidth: true; spacing: 10; enabled: !ui.s.busy
                        Note { visible: view.requested; text: (form.client||"")+"    "+ui.t("Запрос на публикацию") }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 18
                            Rectangle {
                                visible: !!view.picture; Layout.preferredWidth: 160; Layout.preferredHeight: 90
                                radius: 8; color: ui.ghost
                                Image { anchors.fill: parent; source: view.picture; fillMode: Image.PreserveAspectFit; mipmap: true; cache: false }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 8
                                Heading { Layout.fillWidth: true; text: titleField.text }
                                Caption { Layout.fillWidth: true; text: itemId.text?ui.t("Обновить публикацию")+"  "+itemId.text:ui.t("Создать новую публикацию") }
                                Note { objectName:"workshopLineCount"; text: lang.toUpperCase()+"    "+ui.t("Собственные строки")+"    "+ui.num(form.owned)+"    "+ui.t(view.picture?"С обложкой":"Без обложки") }
                            }
                        }
                        ScrollView {
                            Layout.fillWidth: true; Layout.preferredHeight: panel.height<700?74:100; clip: true
                            TextArea { text: body.text; readOnly: true; selectByMouse: true
                                textFormat: TextEdit.PlainText; wrapMode: TextEdit.Wrap; font.pixelSize: 14
                                color: ui.ink; padding: 10; background: Rectangle { radius: 8; color: ui.ghost } }
                        }
                        CreditLinks {}
                        Note { text: ui.t(requireOriginal?"Оригинал указан в файле мода.":"В файле мода нет зависимости от оригинала.")+" "+ui.t("База нужна LexLoom. Не включайте её в плейсет.") }
                        Rule {}
                        Note { text: ui.t("После отправки проверьте страницу и условия Workshop. При ошибке сначала проверьте, не создан ли предмет.") }
                        Btn { visible: !!form.id && !requested && !retired && !form.sentItem; enabled: itemId.text===form.id
                            Layout.preferredWidth: 260; text: ui.t("Управление в Workshop"); onClicked:view.manage() }
                    }
                    RowLayout {
                        visible: step===3; Layout.fillWidth: true; spacing: 16
                        ColumnLayout {
                            Layout.preferredWidth: 292; Layout.fillWidth: true
                            Heading { text: ui.t("Каталог") }
                            Image { objectName: "squarePreview"; source: view.picture; mipmap:true
                                Layout.fillWidth:true; Layout.preferredWidth:292; Layout.preferredHeight:292; fillMode: Image.PreserveAspectFit }
                            Note { text: "thumbnail.jpg    1024 × 1024" }
                        }
                        ColumnLayout {
                            Layout.preferredWidth: 518; Layout.fillWidth: true
                            Heading { text: ui.t("Галерея") }
                            Image { objectName: "galleryPreview"; source: form.gallery||""; mipmap:true
                                Layout.fillWidth:true; Layout.preferredWidth:518; Layout.preferredHeight:292; fillMode: Image.PreserveAspectFit }
                            Note { text: "gallery.jpg    1600 × 900" }
                        }
                    }
                    Note { visible: step===3; text: ui.t("При совместимом сеансе Steam LexLoom автоматически применит выбранные зависимости и метки, а также добавит кадр при наличии.") }
                }
            }
            RowLayout {
                visible:step===4; enabled:!ui.s.busy && !form.sentItem
                Layout.fillWidth: true; spacing: 14
                Caption { Layout.fillWidth: true; maximumLineCount: 1; elide: Text.ElideRight
                    text: steam.connected?"Steam    "+steam.account:ui.t("Требуется вход в Steam") }
                Btn { symbol: "plug"; objectName: "steamPublication"; primary: !steam.connected
                    text: ui.t(steam.connected?"Сменить аккаунт":"Войти в Steam"); onClicked: { approved=false; ui.showSteam() } }
                Caption { text: ui.t("Видимость в Workshop") }
                Choice { id: access; objectName: "workshopAccess"; skin: ui; Layout.preferredWidth: 188
                    enabled: !view.requested; onActivated: approved=false
                    model: [ui.t("Только я"),ui.t("По ссылке"),ui.t("Только друзья"),ui.t("Для всех")] }
            }
            WorkshopBundleNote {
                objectName:"bundlePreview"; visible:step===4 && !form.sentItem
                skin:view.ui; form:view.form; original:view.requireOriginal; updating:!!itemId.text
                gallery:view.useArt && !!view.form.gallery; versions:view.versionSelection
            }
            RowLayout {
                visible: step===4; Layout.fillWidth: true; spacing: 10; enabled: !ui.s.busy && !form.sentItem
                Btn { objectName: "sendRights"; Layout.fillWidth: true; chosen: rights
                    text: (rights?"☑   ":"☐   ")+ui.t("У меня есть права на публикацию")
                    onClicked: { rights=!rights; approved=false } }
                Btn { objectName: "approveUpload"; Layout.fillWidth: true; chosen: approved
                    enabled: steam.connected && rights && !(view.requested && submitting)
                    text: (approved?"☑   ":"☐   ")+ui.t(itemId.text?"Подтверждаю обновление и видимость":"Подтверждаю создание публикации")
                    onClicked: approved=!approved }
            }
            RowLayout {
                Layout.fillWidth: true
                Note { objectName:"bundleReceipt"; text: ui.s.busy?ui.t(step===4?"Отправка в Steam…":"Подготовка…"):!form.owned?ui.t("Нет собственных переводов. Сначала примените перевод в проекте."):ui.s.message
                       maximumLineCount: form.sentItem?8:2; elide: Text.ElideRight; color: form.owned && !form.saveFailed && (!form.bundle || form.bundle.state==="confirmed")?ui.blue:ui.amber }
                Btn { objectName: "openWorkshopReceipt"; visible: view.workshop && !retired && !!form.id && !ui.s.busy
                    text: ui.t("Открыть в Workshop"); onClicked: bridge.openWorkshopItem(form.id) }
                Btn { visible: !!form.package; text: ui.t("Открыть папку"); onClicked: ui.cmd("openPackage") }
            }
            Rule {}
            RowLayout {
                Layout.fillWidth: true; enabled: !ui.s.busy || ui.s.uploading
                Btn { objectName: "publicationBack"; visible: step!==0; Layout.preferredWidth: 112; text: ui.t(ui.s.uploading?"Свернуть":step===1?"Изменить":"Назад")
                      onClicked: {
                          if (ui.s.uploading) { ui.cmd("home"); return }
                          if (view.requested) { ui.cmd("mcp"); return }
                          approved=false; submitting=false; step=step===4?returnStep:step===3?previousStep:step-1
                      } }
                Btn { objectName: "publicationSave"; visible: step<2; Layout.preferredWidth: 124; text: ui.t("В черновики"); onClicked: save(false) }
                Item { Layout.fillWidth: true }
                Btn { objectName: "publicationPreview"; visible: step===0; Layout.preferredWidth: 150
                      text: ui.t("Предпросмотр"); onClicked: { sync(); step=1 } }
                Btn { objectName: "localPackage"; visible: step<3; enabled: form.owned>0 && (step!==2 || rights)
                      text: ui.t("Собрать пакет"); primary: !view.workshop; onClicked: save(true) }
                Btn { objectName: step===2?"workshopOptions":"publishDirect"; visible: step<3 && view.workshop; primary: true
                    symbol: "export"; Layout.preferredWidth: 220; enabled: !retired && !form.sentItem && form.owned>0 && (step!==2 || rights)
                    text: ui.t(itemId.text?"Обновить в Steam…":"Опубликовать в Steam…")
                    onClicked: view.reviewSteam() }
                Btn { objectName: "sendWorkshop"; visible: step===4; primary: true; Layout.preferredWidth: 210
                    enabled: approved && rights && steam.connected && !ui.s.busy && !form.sentItem
                    text: ui.t(itemId.text?"Обновить в Steam":"Опубликовать в Steam")
                    onClicked: {
                        sync()
                        submitting=true
                        bridge.sendWorkshop(pages,lang,itemId.text,useArt,steam.path,steam.account,[2,3,1,0][access.currentIndex],rights && approved,requireOriginal,versionSelection)
                        approved=false
                    }
                }
            }
        }
    }
}
