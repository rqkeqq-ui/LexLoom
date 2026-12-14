import QtQuick

FormField {
    id: query
    required property string clearName
    rightPadding: 38
    ControlButton {
        objectName: query.clearName; ui: query.skin; text: "×"; size: 19; flat: true
        width: 30; height: 30; anchors.right: parent.right; anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter; visible: query.text.length>0
        Accessible.name: query.skin.t("Очистить поиск")
        onClicked: { query.clear(); query.forceActiveFocus(); query.accepted() }
    }
}
