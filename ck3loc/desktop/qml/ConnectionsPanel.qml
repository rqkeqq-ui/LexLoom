import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl

Popup {
    id: popup
    required property var ui
    readonly property var config: preferences.data
    onAboutToShow: if (config.current!==ui.s.provider) preferences.selectProvider(ui.s.provider)
    width: 548; height: Math.min(780,ui.height-120)
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    padding: 18; x: ui.width-width-10-parent.mapToItem(ui,0,0).x; y: 96-parent.mapToItem(ui,0,0).y; focus: true
    background: Rectangle { radius: 12; color: popup.ui.panel; border.color: popup.ui.borderColor }
    function showProvider(id) {
        preferences.selectProvider(id)
        popup.close()
        ui.cmd("api")
    }
    component LabelText: Text { font.family: "Segoe UI"; font.pixelSize: 14; color: popup.ui.ink
        textFormat: Text.PlainText; elide: Text.ElideRight }
    contentItem: Column {
        spacing: 12
        LabelText { text: ui.t("Подключения"); font.pixelSize: 19; font.bold: true }
        ListView {
            width: parent.width; height: parent.height-92; clip: true
            model: popup.config.providers
            ScrollBar.vertical: ScrollBar {}
            delegate: Item {
                required property var modelData
                readonly property var status: popup.config.health[modelData.id]
                width: ListView.view.width-12; height: 68
                readonly property bool primary: modelData.id===ui.s.provider
                Impl.IconImage { y: 15; width: 18; height: 18; color: primary?ui.blue:ui.muted; source: ui.ico("plug") }
                LabelText { x: 30; y: 10; width: 236; font.bold: true; color: primary?ui.blue:ui.ink
                    text: ui.providerTitle(modelData.id)+(primary?"    ✓":"") }
                LabelText { x: 30; y: 35; width: 403; font.pixelSize: 12; color: ui.muted
                    text: [status.checked?ui.formatStamp(status.checked):"",ui.t(status.reason)].filter(Boolean).join("    ") }
                LabelText { x: 272; y: 10; width: 170; font.pixelSize: 13
                    color: status.state==="ready"?ui.green:["login","limit","funds"].includes(status.state)?ui.amber:
                        status.state==="offline"?ui.red:status.state==="authorized"?ui.blue:ui.muted
                    text: ui.t(({unchecked:"Не проверено",missing:"Не настроено",checking:"Проверяется",authorized:"Авторизован",catalogue:"Список моделей доступен",
                        ready:"Работает",limit:"Лимит",funds:"Недостаточно средств",login:"Нужен вход",offline:"Недоступно"})[status.state]) }
                MouseArea { width: 432; height: parent.height; onClicked: popup.showProvider(modelData.id) }
                ControlButton { ui: popup.ui; x: 444; y: 12; width: 40; height: 40; flat: true; symbol: "refresh"
                    Accessible.name: ui.t("Проверить")+" "+modelData.id; enabled: status.state!=="checking"
                    onClicked: preferences.checkConnection(modelData.id) }
                Rectangle { y: parent.height-1; width: parent.width; height: 1; color: ui.borderColor }
            }
        }
        Row {
            spacing: 12
            ControlButton { objectName: "connectionSettings"; ui: popup.ui; width: 200; height: 40; text: ui.t("Настройка API"); symbol: "settings"
                onClicked: popup.showProvider(ui.s.provider) }
            ControlButton { ui: popup.ui; width: 298; height: 40; text: ui.t("Проверить без расходов"); symbol: "refresh"; primary: true
                onClicked: popup.config.providers.forEach(p=>preferences.checkConnection(p.id)) }
        }
    }
}
