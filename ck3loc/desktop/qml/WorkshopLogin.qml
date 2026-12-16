import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: popup
    required property var ui
    readonly property var info: workshopAccount.data
    readonly property bool managing: !!info.ownerMode
    readonly property bool reviewing: info.ownerMode==="review"
    readonly property bool sending: info.ownerMode==="sending"
    readonly property bool signingIn: !info.connected && !managing
    readonly property bool wantsCode: !!info.guardMethods?.length
    readonly property var accessCodes: ["private","unlisted","friends","public"]
    readonly property var accessNames: [ui.t("Только я"),ui.t("По ссылке"),ui.t("Только друзья"),ui.t("Для всех")]
    function visibilityName(code) { return accessNames[accessCodes.indexOf(code)] || "—" }
    function list(values) { return (values || []).join(", ") || "—" }
    function ownerDescription() {
        const d=info.details
        if (!d || !d.item) return info.notice || ""
        const summary=[d.title, d.url, "CK3    App ID "+d.app+"    "+ui.t("Аккаунт Steam")+"  "+d.owner_ref]
        if (info.ownerAction==="workshop_delete") {
            summary.push(ui.t("Безвозвратно удалить эту публикацию из Steam Workshop. Локальные переводы, файлы и история сохранятся."))
        } else if (info.ownerAction==="workshop_visibility") {
            summary.push(ui.t("Видимость в Workshop")+"    "+visibilityName(d.before)+"  →  "+visibilityName(d.visibility))
        } else if (info.ownerAction==="workshop_gallery") {
            summary.push(ui.t("Иллюстрация для галереи")+"    1600 × 900    JPEG",
                         "SHA-256    "+d.sha256)
            if (d.replace_preview) summary.push(ui.t("Удалить")+"    "+d.replace_preview)
            if (d.pending) summary.push(ui.t("Проверьте галерею перед повторной отправкой"))
        } else if (info.ownerAction==="workshop_metadata") {
            summary.push(ui.t("Обновить необходимые предметы и метки Workshop. Плейсет и файлы игры не изменятся."),
                "Community Database    "+d.database+"    "+ui.t("Не включайте базу в плейсет."),
                ui.t(d.require_original?"С зависимостью от оригинала":"Без зависимости от оригинала")+"    "+d.id,
                ui.t("Добавить")+"    "+list(d.add), ui.t("Удалить")+"    "+list(d.remove),
                ui.t("Версии игры")+"    "+list(d.versions),ui.t("Метки Workshop")+"    "+list(d.tags))
        } else {
            const stats=d.statistics || {}
            summary.push(ui.t("Видимость")+"    "+visibilityName(d.visibility),
                ui.t("Просмотры")+"  "+ui.num(stats.views)+"     "+ui.t("Подписчики")+"  "+ui.num(stats.subscriptions)+
                "     "+ui.t("В избранном")+"  "+ui.num(stats.favorited),
                ui.t("Метки Workshop")+"    "+list(d.tags),ui.t("Необходимые предметы Workshop")+"    "+list(d.children),
                ui.t("Галерея")+"    "+(d.gallery||[]).length)
        }
        return summary.join("\n\n")
    }
    objectName:"communityLogin"
    anchors.centerIn: Overlay.overlay
    width:Math.min(managing?610:470,ui.width-32)
    height:managing?Math.min(ui.height-32,546):body.implicitHeight+48
    closePolicy:sending?Popup.NoAutoClose:Popup.CloseOnEscape|Popup.CloseOnPressOutside
    padding:24; modal:true; focus:true; z:500
    background:Rectangle { color:popup.ui.panel; border.color:popup.ui.borderColor; radius:14 }
    Connections {
        target:workshopAccount
        function onDialog() { popup.open() }
        function onChanged() {
            if (!popup.wantsCode) guard.clear()
            if (popup.info.busy || !popup.info.credentials) password.clear()
            if (popup.info.connected) account.clear()
        }
    }
    onClosed:{
        account.clear()
        password.clear()
        guard.clear()
        if(managing) workshopAccount.dismissPublication()
        if(!info.connected && info.busy) workshopAccount.disconnect_session()
        if(info.pending.length) workshopAccount.decide(false)
    }
    component Caption: Text {
        Layout.fillWidth:true; wrapMode:Text.Wrap; color:popup.ui.ink; font.pixelSize:15
        font.family:"Segoe UI"; textFormat:Text.PlainText
    }
    component Btn: ControlButton {
        ui:popup.ui; Layout.fillWidth:true; Layout.preferredHeight:38
        // Avoid feeding the elided caption width back into the row when confirmation appears.
        Layout.preferredWidth:1
    }
    contentItem:ColumnLayout {
        id:body; spacing:14
        Caption { font.pixelSize:20; font.weight:Font.DemiBold
            text:popup.managing||popup.info.pending.length?"Steam Workshop":"Steam Community / Workshop" }
        ColumnLayout {
            visible: popup.managing; Layout.fillWidth:true; Layout.fillHeight:true; spacing:12
            Image {
                visible:!!popup.info.details?.preview; source:popup.info.details?.preview||""
                Layout.fillWidth:true; Layout.preferredHeight:140; fillMode:Image.PreserveAspectFit
                mipmap:true; cache:false
            }
            ScrollView {
                Layout.fillWidth:true; Layout.fillHeight:true; clip:true; contentWidth:availableWidth
                TextArea {
                    objectName:"ownerInformation"; readOnly:true; selectByMouse:true
                    text:popup.ownerDescription(); textFormat:TextEdit.PlainText
                    font.family:"Segoe UI"; font.pixelSize:14; color:ui.ink; wrapMode:TextEdit.Wrap; padding:12
                    background:Rectangle { color:ui.ghost; radius:8 }
                    onTextChanged:cursorPosition=0
                }
            }
            RowLayout {
                visible:popup.info.ownerMode==="manage"
                Choice { id:access; objectName:"ownerVisibility"; skin:ui; Layout.fillWidth:true; Layout.preferredWidth:1
                    model:popup.accessNames; currentIndex:Math.max(0,popup.accessCodes.indexOf(popup.info.details?.visibility)) }
                Btn { objectName:"reviewVisibility"; text:ui.t("Изменить видимость")
                    onClicked:workshopAccount.previewPublication("workshop_visibility",popup.accessCodes[access.currentIndex]) }
            }
            RowLayout {
                visible:popup.info.ownerMode==="manage"
                Btn { objectName:"reviewMetadata"; text:ui.t("Зависимости и метки")
                    onClicked:workshopAccount.previewPublication("workshop_metadata","") }
                Btn { objectName:"reviewDeletion"; text:ui.t("Удалить из Workshop")
                    onClicked:workshopAccount.previewPublication("workshop_delete","") }
            }
            Btn { objectName:"reviewGallery"; visible:popup.info.ownerMode==="manage" && !!popup.info.details?.canUpload
                text:ui.t("Иллюстрация для галереи")+"    1600 × 900"
                onClicked:workshopAccount.previewPublication("workshop_gallery","") }
            RowLayout {
                Btn { objectName:"dismissOwner"; enabled:!popup.sending; text:ui.t(popup.reviewing?"Отмена":"Закрыть")
                    onClicked:popup.close() }
                Btn { objectName:"confirmOwnerChange"; visible:popup.reviewing; primary:true
                    text:ui.t(popup.info.ownerAction==="workshop_delete"?"Подтвердить удаление":"Подтвердить")
                    onClicked:workshopAccount.confirmPublication() }
            }
        }
        ColumnLayout {
            visible:!popup.managing; Layout.fillWidth:true; spacing:10
            RowLayout {
                visible:popup.signingIn
                Btn { objectName:"chooseCommunityPassword"; chosen:!!popup.info.credentials
                    text:ui.t("Логин и пароль")
                    onClicked:workshopAccount.choosePassword() }
                Btn { objectName:"chooseCommunityQR"; chosen:!popup.info.credentials
                    enabled:!chosen || !popup.info.busy || !!popup.info.qr
                    primary:chosen && !popup.info.busy
                    symbol:chosen?"refresh":""
                    text:ui.t(chosen?"Обновить QR-код":"QR-код")
                    onClicked:{ workshopAccount.disconnect_session(); workshopAccount.login() } }
            }
            Caption { text:popup.info.pending.length?ui.t("Отменить подписку на предмет Steam?")+"  "+popup.info.pending.join(", "):
                (popup.info.notice||ui.t("Войти в Steam Community"))+
                (popup.info.connected && popup.info.owner?"    "+popup.info.owner:"") }
            ColumnLayout {
                visible:popup.signingIn && popup.info.credentials && !popup.info.busy
                Layout.fillWidth:true; spacing:8
                FormField { id:account; objectName:"communityUser"; skin:ui; Layout.fillWidth:true
                    maximumLength:64; placeholderText:ui.t("Логин Steam"); onAccepted:password.forceActiveFocus() }
                FormField { id:password; objectName:"communityPassword"; skin:ui; Layout.fillWidth:true
                    maximumLength:256; placeholderText:ui.t("Пароль Steam"); echoMode:TextInput.Password
                    inputMethodHints:Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhHiddenText
                    onAccepted:if(submit.enabled)submit.clicked() }
                Btn { id:submit; objectName:"submitCommunityPassword"; primary:true
                    text:ui.t("Войти"); enabled:account.text.trim().length>0 && password.length>0
                    onClicked:{ workshopAccount.submitPassword(account.text,password.text); password.clear() } }
            }
            ColumnLayout {
                visible:popup.signingIn && popup.wantsCode; Layout.fillWidth:true; spacing:8
                Choice { id:method; skin:ui; Layout.fillWidth:true
                    visible:popup.info.guardMethods.length>1
                    model:[ui.t("Код Steam Guard"),ui.t("Код из письма Steam")] }
                FormField { id:guard; objectName:"communityGuard"; skin:ui; Layout.fillWidth:true
                    maximumLength:10; placeholderText:ui.t("Код Steam Guard"); echoMode:TextInput.Password
                    inputMethodHints:Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhHiddenText
                    onAccepted:if(confirmGuard.enabled)confirmGuard.clicked() }
                Btn { id:confirmGuard; objectName:"submitCommunityGuard"; primary:true
                    text:ui.t("Продолжить"); enabled:guard.text.trim().length>0
                    onClicked:{
                        workshopAccount.submitGuard(popup.info.guardMethods[method.visible?method.currentIndex:0],guard.text)
                        guard.clear()
                    } }
            }
            Image { visible:!!popup.info.qr; source:popup.info.qr; cache:false; smooth:false
                Layout.alignment:Qt.AlignHCenter; Layout.preferredWidth:ui.height<720?200:260; Layout.preferredHeight:Layout.preferredWidth }
            RowLayout {
                visible:!popup.info.pending.length
                Btn { objectName:"rememberWorkshop"; visible:!popup.info.remembered
                    checkable:true; checked:chosen; chosen:!popup.info.connected && !!popup.info.saveLogin
                    text:(chosen?"☑  ":"☐  ")+ui.t("Запомнить вход")
                    enabled:!popup.info.connected || !popup.info.busy
                    onClicked:popup.info.connected ? workshopAccount.remember() :
                        workshopAccount.loginOptions(!chosen,!chosen) }
                Btn { objectName:"autoWorkshop"; visible:!popup.info.connected || popup.info.remembered
                    enabled:popup.info.connected ? !popup.info.busy : !!popup.info.saveLogin
                    checkable:true; checked:chosen; chosen:popup.info.connected ? !!popup.info.reconnect : !!popup.info.autoLogin && enabled
                    text:(chosen?"☑  ":"☐  ")+ui.t("Подключаться при запуске")
                    onClicked:popup.info.connected ? workshopAccount.reconnectOnStartup(!chosen) :
                        workshopAccount.loginOptions(true,!chosen) }
            }
            Caption { visible:!popup.info.pending.length && (popup.info.saveLogin || popup.info.remembered)
                color:ui.muted; text:ui.t("Сохранённый вход доступен LexLoom и MCP через защищённое хранилище ОС.") }
            Btn { objectName:"forgetWorkshop"; visible:!popup.info.connected
                text:ui.t("Удалить сохранённый сеанс")
                onClicked:{ workshopAccount.disconnect_session(); workshopAccount.logout() } }
            RowLayout {
                Btn { objectName:"dismissCommunityLogin"; text:ui.t(popup.info.pending.length||popup.signingIn&&popup.info.busy?"Отмена":"Закрыть"); onClicked:popup.close() }
                Btn { visible:popup.info.connected && !popup.info.pending.length; enabled:!popup.info.busy
                    objectName:"logoutWorkshop"; text:ui.t("Выйти из Workshop"); onClicked:workshopAccount.logout() }
                Btn { visible:!!popup.info.pending.length; text:ui.t("Отписаться"); primary:true
                    objectName:"confirmUnsubscribe"; onClicked:{ workshopAccount.decide(true); popup.close() } }
            }
        }
    }
}
