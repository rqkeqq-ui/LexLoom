import QtQuick

ControlButton {
    id: action
    required property string itemId
    property bool installed: false
    readonly property bool verify: stateCode==="unknown" || (installed && !stateCode)
    readonly property var info: workshopAccount.data
    readonly property string stateCode: info.states[ui.s.appId+"/"+itemId]||""
    readonly property bool subscribed: stateCode==="subscribed" || stateCode==="already"
    objectName:"subscribe_"+itemId
    enabled:!info.busy && !!itemId
    primary: !subscribed && !verify
    chosen: subscribed
    text: ui.t(subscribed?"Отписаться":stateCode==="working"?"Проверка…":verify?"Проверить":"Подписаться")
    onClicked: bridge.workshopAction([itemId],subscribed?"unsubscribe":verify?"check":"subscribe")
    HoverHint { skin:action.ui; hovered:action.hovered
        label:action.ui.t(action.subscribed?"Подписка подтверждена. Загрузкой управляет клиент Steam.":action.installed && action.verify?"Проверить подписку установленного мода":action.stateCode==="unknown"?
            "Steam не подтвердил результат. Проверить без повторной отправки.":"Только этот предмет. Плейсет не изменится.") }
}
