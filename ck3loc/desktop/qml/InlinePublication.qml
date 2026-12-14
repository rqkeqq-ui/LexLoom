import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

ColumnLayout {
    id: editor
    required property var ui
    readonly property var form: ui.s.publication
    readonly property var steam: steamAccount.data
    property var pages
    property bool original: true
    property bool approved: false
    property var versions: []
    property string lang: ""
    spacing: 10
    function sync() {
        pages[lang]={title:titleField.text, text:body.text, cursor:body.cursorPosition}
    }
    function reset() {
        pages=JSON.parse(JSON.stringify(form.pages))
        original=form.requireOriginal!==false
        versions=form.versions||[]
        lang=form.language
        titleField.text=pages[lang].title
        body.text=pages[lang].text
        access.currentIndex=Math.max(0,[2,3,1,0].indexOf(form.visibility))
        approved=false
    }
    Component.onCompleted: reset()
    onSteamChanged: approved=false
    component Note: Text {
        Layout.fillWidth:true; wrapMode:Text.Wrap; color:editor.ui.muted
        font.family:"Segoe UI"; font.pixelSize:13; textFormat:Text.PlainText
    }
    // Give both actions a stable share. Their elided labels depend on the assigned width.
    component Btn: ControlButton {
        ui:editor.ui
        Layout.fillWidth:true; Layout.preferredWidth:1; Layout.preferredHeight:36
    }
    enabled: !ui.s.busy
    Note { text:ui.t("Название")+"    "+lang.toUpperCase()+"    ID "+form.id }
    RowLayout {
        Layout.fillWidth:true; visible:!!form.id && ui.s.game==="ck3"
        Btn { objectName:"openInlineWorkshop"; text:ui.t("Открыть в Workshop")
            onClicked:bridge.openWorkshopItem(form.id) }
        Btn { objectName:"manageInlinePublication"
            text:ui.t("Управление в Workshop")
            onClicked:{ approved=false; workshopAccount.managePublication(form.id,original,versions) } }
    }
    Connections {
        target: workshopAccount
        function onPublicationUpdated(item,value) {
            if (item!==form.id) return
            approved=false
            if (value==="deleted") bridge.authorSection("","overview",0)
            else access.currentIndex=["private","unlisted","friends","public"].indexOf(value)
        }
    }
    TextField { id:titleField; objectName:"inlineTitle"; Layout.fillWidth:true
        onTextChanged:editor.approved=false; color:ui.ink; selectByMouse:true; padding:10
        background:Rectangle { color:ui.ghost; radius:8 } }
    ScrollView {
        Layout.fillWidth:true; Layout.preferredHeight:130; clip:true
        TextArea { id:body; wrapMode:TextEdit.Wrap; color:ui.ink; padding:10
            onTextChanged:editor.approved=false; selectByMouse:true; textFormat:TextEdit.PlainText
            background:Rectangle { color:ui.ghost; radius:8 } }
    }
    Note { text:ui.t("Видимость в Workshop") }
    Choice { id:access; objectName:"inlineAccess"; skin:ui; Layout.fillWidth:true; Layout.preferredHeight:38
        onActivated: editor.approved=false
        model:[ui.t("Только я"),ui.t("По ссылке"),ui.t("Только друзья"),ui.t("Для всех")] }
    Note { text:ui.t("Зависимости") }
    Btn { objectName:"originalDependency"; chosen:original
        text:(original?"☑   ":"☐   ")+ui.t("Зависимость от оригинала")
        onClicked:{ original=!original; approved=false } }
    Note { visible: ui.communityAvailable; text:ui.t("Не включайте базу в плейсет.")+"   Community Database" }
    Note { text:"Translation    "+ui.t("Поддерживаемые версии игры") }
    Flow {
        Layout.fillWidth:true; spacing:6
        Repeater {
            model:editor.form.versionOptions||[]
            ControlButton {
                required property string modelData
                ui:editor.ui; width:140; height:32; text:modelData; chosen:editor.versions.includes(modelData)
                onClicked:{ editor.versions=chosen?editor.versions.filter(v=>v!==modelData):editor.versions.concat([modelData]); editor.approved=false }
            }
        }
    }
    Note { visible:versions.length>0; text:ui.t("Метки Workshop")+"    "+versions.join(", ") }
    RowLayout {
        Layout.fillWidth:true
        Btn { text:ui.t("В черновики"); onClicked:{ sync(); bridge.savePublication(pages,lang,form.id,true,false,original,versions) } }
        Btn { objectName:"localPackage"; text:ui.t("Собрать пакет"); enabled:form.owned>0
            onClicked:{ sync(); bridge.savePublication(pages,lang,form.id,true,true,original,versions) } }
    }
    Note { visible:!!ui.s.message; text:ui.s.message; color:form.saveFailed || (form.bundle && form.bundle.state!=="confirmed")?ui.amber:ui.muted }
    Btn { visible:!steam.connected; text:ui.t("Войти в Steam"); onClicked:ui.showSteam() }
    Note { visible:steam.connected; text:"Steam    "+steam.account }
    WorkshopBundleNote {
        objectName:"inlineBundlePreview"; visible:steam.connected && !editor.form.sentItem
        skin:editor.ui; form:editor.form; original:editor.original; updating:true; gallery:!!editor.form.gallery; versions:editor.versions
    }
    Btn { objectName:"approveInlineUpload"; visible:steam.connected; enabled:!form.sentItem; chosen:approved; text:(approved?"☑   ":"☐   ")+ui.t("Подтверждаю права, обновление и видимость")
        onClicked:approved=!approved }
    Btn { objectName:"sendInlineWorkshop"; visible:steam.connected; enabled:approved && form.owned>0 && !form.sentItem; primary:true; text:ui.t("Обновить в Steam")
        onClicked:{
            sync()
            bridge.sendWorkshop(pages,lang,form.id,true,steam.path,steam.account,[2,3,1,0][access.currentIndex],approved,original,versions)
            approved=false
        }
    }
    Btn { text:ui.t("Отмена"); onClicked:bridge.authorSection("","overview",0) }
}
