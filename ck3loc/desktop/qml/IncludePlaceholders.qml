import QtQuick

PlanCheckBox {
    visible: ["remaining","all"].includes(ui.s.planScope)
    checked: (ui.s.planOptions||{}).include_placeholders!==false
    text: ui.t("Переводить заглушки")
    onClicked: bridge.togglePlaceholders()
}
