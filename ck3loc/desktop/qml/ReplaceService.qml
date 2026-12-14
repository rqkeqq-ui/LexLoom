import QtQuick

PlanCheckBox {
    id: option
    required property var plan
    readonly property var workspace: ui.s
    visible: ["openai","claude","chatgpt","external_llm"].includes(workspace.planProvider)
             && workspace.planScope==="remaining"
    checked: !!(workspace.planOptions||{}).replace_service
    text: ui.t("Заменить непроверенный машинный перевод")+
          (checked && !workspace.planning?"   "+ui.num(plan.replace_count||0):"")
    onClicked: bridge.toggleReplaceService()
}
