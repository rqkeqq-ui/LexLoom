import QtQuick

ControlButton {
    id: link
    required property string itemId
    readonly property string title: ui.t("Открыть в Steam Workshop")
    visible: /^[1-9][0-9]{0,19}$/.test(itemId) && (itemId.length<20 || itemId<"18446744073709551616")
    Accessible.name: title
    symbol: "link"
    text: width<65 ? "" : width<215 ? "Workshop" : title
    onClicked: bridge.openWorkshopItem(itemId)
    HoverHint { skin:link.ui; hovered:link.hovered; label:link.title }
}
