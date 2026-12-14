import QtQuick
import QtQuick.Controls.Basic

Popup {
    id: popup
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    required property var ui
    readonly property var info: ui.s.community
    readonly property string statusText: ui.t(({missing:"Глоссарий не найден",disabled:"Отключена",invalid:"Файл повреждён",
        incompatible:"Обновите приложение",ready:"Подключена",checking:"Проверяется",downloading:"Загрузка…",
        unsupported:"Только для CK3"})[info.state]||"Не проверено")
    readonly property color statusColor: info.state==="ready"?ui.green:["missing","invalid"].includes(info.state)?ui.red:
        ["incompatible","downloading"].includes(info.state)?ui.amber:ui.muted
    width: 506; padding: 20; margins: 8; focus: true
    background: Rectangle { objectName:"databaseSurface"; radius: 12; color: popup.ui.panel; border.color: popup.ui.borderColor }
    component LabelText: Text { font.family: "Segoe UI"; font.pixelSize: 14; color: popup.ui.ink; textFormat: Text.PlainText }
    contentItem: Column {
        spacing: 18
        LabelText { text: "Community Database"; font.bold: true; font.pixelSize: 19 }
        LabelText { text: popup.statusText; color: popup.statusColor; font.bold: true }
        Repeater {
            model: [[ui.t("Версия"),popup.info.version||"—"],[ui.t("Проверено"),ui.formatStamp(popup.info.checked)],
                [ui.t("Термины")+"    "+ui.languageTitle(ui.s.source)+" → "+ui.languageTitle(ui.s.target),popup.info.version?ui.num(popup.info.terms):"—"]]
            Item {
                required property var modelData
                width: popup.availableWidth; height: 22
                LabelText { text: parent.modelData[0]; color: ui.muted }
                LabelText { text: parent.modelData[1]; anchors.right: parent.right }
            }
        }
        LabelText { width: popup.availableWidth; text: ui.t("Не включайте базу в playset — она нужна только приложению.")
            color: ui.blue; wrapMode: Text.Wrap }
        Row {
            spacing: 8
            ControlButton { ui: popup.ui; width: 135; height: 38; text: ui.t("Проверить"); symbol: "refresh"
                enabled: !["unsupported","checking"].includes(popup.info.state); onClicked: bridge.checkCommunity() }
            ControlButton { ui: popup.ui; width: 150; height: 38; text: popup.info.state==="disabled"?ui.t("Подключить"):"Steam Workshop"
                enabled: popup.info.state!=="unsupported"
                onClicked: popup.info.state==="disabled"?preferences.apply({community_db_enabled:true}):ui.cmd("communityPage") }
            ControlButton { ui: popup.ui; width: 165; height: 38; text: ui.t("Глоссарий"); symbol: "book"; primary: true
                onClicked: { popup.close(); ui.cmd("glossary") } }
        }
    }
}
