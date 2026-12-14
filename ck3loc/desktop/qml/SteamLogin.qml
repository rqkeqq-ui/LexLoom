import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts
import QtQuick.Dialogs as Dialogs

FocusScope {
    id: view
    required property var ui
    visible: false
    z: 100
    property var model: steamAccount.data
    readonly property string phase: model.state
    readonly property bool ready: phase==="ready" || phase==="error" || phase==="missing"
    readonly property bool challenge: phase==="password" || phase==="guard"
    readonly property bool pending: phase==="installing" || phase==="connecting" || phase==="mobile"
    readonly property bool compact: height < 720
    function showForm() {
        secret.clear()
        if (!user.text && model.savedUser) user.text=model.savedUser
        visible=true
        forceActiveFocus()
        if (ready && model.installed) user.forceActiveFocus()
    }
    function dismiss() {
        secret.clear()
        if (!model.connected && phase!=="installing") steamAccount.cancel()
        visible=false
    }
    function submit() {
        if (!connectBtn.enabled) return
        if (challenge) {
            steamAccount.submit(secret.text)
            secret.clear()
        } else steamAccount.login(user.text)
    }
    onPhaseChanged: {
        if (!secret) return
        secret.clear()
        if (challenge && visible) Qt.callLater(function() { if (view.visible && view.challenge) secret.forceActiveFocus() })
    }
    Dialogs.FileDialog {
        id: chooser
        title: ui.t("Выберите установленный SteamCMD"); nameFilters: ["SteamCMD (steamcmd.exe)"]
        onAccepted: steamAccount.selectFile(selectedFile)
    }
    component Caption: Text {
        Layout.fillWidth: true; color: view.ui.ink
        font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; wrapMode: Text.Wrap
    }
    component Hint: Caption { color: view.ui.muted; font.pixelSize: 13; lineHeight: 1.15 }
    component Btn: ControlButton { ui: view.ui; Layout.preferredHeight: 38; Layout.preferredWidth: 168 }
    Rectangle { anchors.fill: parent; color: "#6610192a" }
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onWheel: wheel => wheel.accepted=true }
    Rectangle {
        objectName: "steamPanel"; width: Math.min(544,parent.width-40); height: form.implicitHeight+2*form.y
        anchors.centerIn: parent; color: ui.panel; border.color: ui.borderColor; radius: 16
        ColumnLayout {
            id: form; x:24; y:view.compact?16:24; width:parent.width-48; spacing:view.compact?7:9
            RowLayout {
                Layout.fillWidth: true; spacing: 14
                Rectangle {
                    implicitWidth: 46; implicitHeight: 46; radius: 12; color: ui.active
                    Impl.IconImage { anchors.centerIn: parent; source: ui.ico("plug"); color: ui.blue; width: 22; height: 22 }
                }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 3
                    Caption { text: ui.t(modelState()); font.pixelSize: 21; font.weight: Font.DemiBold
                        function modelState() {
                            if(view.model.connected || (workshopAccount.data.connected && view.ready)) return "Аккаунт Steam"
                            return phase==="guard"||phase==="mobile"?"Steam Guard":"Вход в Steam"
                        }
                    }
                }
                Btn { objectName:"steamDismiss"; flat:true; Layout.preferredWidth:34; text:"×"; size:22
                    Accessible.name:ui.t("Закрыть"); onClicked:view.dismiss() }
            }
            Rectangle {
                Layout.fillWidth:true; implicitHeight:community.implicitHeight+24
                color:ui.active; radius:10
                ColumnLayout {
                    id:community; x:12; y:12; width:parent.width-24; spacing:6
                    readonly property var session:workshopAccount.data
                    Caption { font.weight:Font.DemiBold; text:"Steam Community / Workshop" }
                    Hint {
                        text:community.session.connected?
                            (community.session.notice || ui.t("Вход в Workshop выполнен"))+"    "+community.session.owner:
                            community.session.notice || ui.t("Сохранённый вход доступен LexLoom и MCP через защищённое хранилище ОС.")
                    }
                    RowLayout {
                        Layout.fillWidth:true; spacing:6
                        Btn { objectName:"workshopPasswordButton"; Layout.fillWidth:true; Layout.preferredWidth:142
                            visible:!community.session.connected
                            text:ui.t("Логин и пароль")
                            onClicked:{secret.clear(); workshopAccount.choosePassword()} }
                        Btn { objectName:"workshopLoginButton"; Layout.fillWidth:true
                            Layout.preferredWidth:community.session.connected?234:92
                            text:ui.t(community.session.connected?"Управление сеансом Workshop":"QR-код")
                            onClicked:{secret.clear(); workshopAccount.login()} }
                    }
                    RowLayout {
                        visible:!community.session.connected
                        Layout.fillWidth:true
                        Btn { objectName:"saveCommunityLogin"; Layout.fillWidth:true
                            checkable:true; chosen:!!community.session.saveLogin; checked:chosen
                            text:(chosen?"☑  ":"☐  ")+ui.t("Запомнить вход")
                            onClicked:workshopAccount.loginOptions(!chosen,!chosen) }
                        Btn { objectName:"autoCommunityLogin"; Layout.fillWidth:true; Layout.preferredWidth:228
                            checkable:true; enabled:!!community.session.saveLogin
                            chosen:enabled && !!community.session.autoLogin; checked:chosen
                            text:(chosen?"☑  ":"☐  ")+ui.t("Подключаться при запуске")
                            onClicked:workshopAccount.loginOptions(true,!chosen) }
                    }
                }
            }
            Rectangle {
                Layout.fillWidth:true; implicitHeight:summary.implicitHeight+28; color:ui.ghost; radius:10
                ColumnLayout {
                    id: summary; x:14; y:14; width:parent.width-28; spacing:6
                    Caption { font.weight:Font.DemiBold; text:ui.t("SteamCMD для отправки файлов") }
                    Caption {
                        color: view.model.connected?ui.green:ui.ink
                        text: view.model.connected?ui.t("Вход выполнен")+"       "+view.model.account:
                              phase==="installing"?ui.t("Загрузка и обновление SteamCMD…"):
                              phase==="connecting"?ui.t("Проверка подключения к Steam…"):
                              !view.model.installed?ui.t("Для загрузки файлов нужен SteamCMD"):
                              phase==="mobile"?ui.t("Подтвердите вход в приложении Steam"):
                              view.challenge?"Steam       "+view.model.account:ui.t("SteamCMD установлен")
                    }
                    Hint { text: !view.model.installed ? ui.t("LexLoom загрузит SteamCMD с сервера Valve и проверит цифровую подпись. Права администратора не нужны.") : view.model.path
                        maximumLineCount:view.compact&&view.model.installed?1:2; elide: Text.ElideMiddle }
                    ProgressBar { Layout.fillWidth:true; visible:view.pending; indeterminate:visible }
                }
            }
            RowLayout {
                visible:view.ready; Layout.fillWidth:true
                Btn { objectName:"installSteam"; Layout.fillWidth:true; primary:!view.model.installed
                      symbol:"refresh"; text:ui.t(view.model.installed?"Проверить обновления":"Установить SteamCMD")
                      onClicked:steamAccount.install() }
                Btn { Layout.fillWidth:true; symbol:"folder"; text:ui.t("Выбрать файл…"); onClicked:chooser.open() }
            }
            ColumnLayout {
                visible:view.ready && view.model.installed; Layout.fillWidth:true; spacing:8
                Caption { text:ui.t("Имя учётной записи Steam"); font.weight:Font.DemiBold }
                FormField { id:user; objectName:"steamUser"; skin:ui; Layout.fillWidth:true; maximumLength:64
                    placeholderText:ui.t("Логин Steam"); onAccepted:view.submit() }
            }
            ColumnLayout {
                visible:view.challenge; Layout.fillWidth:true; spacing:8
                Caption { text:ui.t(phase==="guard"?"Код Steam Guard":"Пароль Steam"); font.weight:Font.DemiBold }
                FormField { id:secret; objectName:"steamSecret"; skin:ui; Layout.fillWidth:true
                    echoMode:TextInput.Password; maximumLength:phase==="guard"?10:256
                    inputMethodHints:Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhHiddenText
                    onAccepted:view.submit() }
            }
            RowLayout {
                visible:view.model.installed && (view.ready || view.model.connected)
                Btn { objectName:"rememberSteam"; chosen:!!view.model.remember; Layout.fillWidth:true
                    checkable:true; checked:chosen
                    text:ui.t("Запомнить логин SteamCMD")+"    "+ui.t(chosen?"Да":"Нет")
                    onClicked:steamAccount.preferences(!chosen,false) }
                Btn { objectName:"autoSteam"; chosen:!!view.model.reconnect; Layout.fillWidth:true
                    enabled:view.model.remember; checkable:true; checked:chosen
                    text:ui.t("Автовход в SteamCMD")+"    "+ui.t(chosen?"Да":"Нет")
                    onClicked:steamAccount.preferences(true,!chosen) }
            }
            Hint { visible:!!view.model.notice; color:ui.red; text:view.model.notice }
            Hint { visible:!view.compact || !view.model.notice; text:ui.t(view.model.connected?
                    "Отправку нужно подтвердить отдельно. Отключение завершает сеанс LexLoom. Доверенные устройства управляются в Steam.":
                    "Пароль и код передаются локальному SteamCMD. LexLoom их не сохраняет. Steam может запомнить это устройство.") }
            RowLayout {
                Layout.fillWidth:true
                Btn { objectName:"steamDisconnect"; visible:view.model.connected; text:ui.t("Отключить сеанс")
                      onClicked:{ steamAccount.preferences(false,false); steamAccount.cancel(); user.clear() } }
                Item { Layout.fillWidth:true }
                Btn { objectName:"steamRetry"; visible:phase==="mobile" || (phase==="error" && user.text.length>0 && view.model.installed)
                      Layout.preferredWidth:142; symbol:"refresh"; text:ui.t("Повторить вход")
                      onClicked:{ secret.clear(); steamAccount.cancel(); steamAccount.login(user.text) } }
                Btn { text:ui.t(view.model.connected?"Готово":view.ready||phase==="installing"?"Закрыть":"Отмена")
                      primary:view.model.connected; onClicked:view.dismiss() }
                Btn { id:connectBtn; objectName:"steamConnect"; primary:true; Layout.preferredWidth:158
                    visible:view.model.installed && (view.ready||view.challenge)
                    enabled:visible && (view.challenge?secret.length>0:user.text.trim().length>0)
                    text:ui.t(view.challenge?"Продолжить":"Войти в SteamCMD"); onClicked:view.submit() }
            }
        }
    }
}
