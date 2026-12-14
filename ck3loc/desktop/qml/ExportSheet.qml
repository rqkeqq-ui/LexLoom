import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Rectangle {
    id: sheet
    required property var ui
    objectName: "exportSheet"
    width: Math.min(846,parent.width-24); height: Math.min(868,parent.height-20)
    color: ui.panel; border.color: ui.borderColor; radius: 14
    readonly property var d: tasks.data
    readonly property var pack: d.package||({})
    readonly property var archives: pack.archives||[]
    readonly property bool busy: ui.s.busy
    readonly property bool ready: !busy && d.action==="export" && amount.acceptableInput && Number(amount.text)===pack.amount
    property bool reading: false
    function size(n) { return !n?"—":n<1024?n+" "+ui.t("Б"):"≈ "+ui.num(Math.round(n/1024))+" "+ui.t("КиБ") }
    function refresh() {
        if (busy || !amount.acceptableInput) return
        tasks.packageOptions(["jsonl","xliff","yml"][format.currentIndex],
            ["outdated","missing","stale","all"][scope.currentIndex],
            ["keys","archives","characters"][mode.currentIndex],Number(amount.text))
    }
    onDChanged: if (d.kind==="export" && d.mid===undefined && scope) {
        reading=false; format.currentIndex=0; scope.currentIndex=0; mode.currentIndex=0; amount.text="500"
    }
    component Label: Text {
        color: sheet.ui.ink; font.family: "Segoe UI"; font.pixelSize: 14
        textFormat: Text.PlainText; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Muted: Label { color: sheet.ui.muted; font.pixelSize: 13 }
    component Btn: ControlButton { ui: sheet.ui; Layout.preferredHeight: 38; Layout.preferredWidth: 152 }
    component Rule: Rectangle { color: sheet.ui.borderColor; Layout.fillWidth: true; implicitHeight: 1 }
    component Cell: Label { height: parent.height; font.pixelSize: 13 }
    MouseArea { anchors.fill: parent }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 22; spacing: sheet.height<700?8:16
        RowLayout {
            Rectangle {
                implicitWidth: 42; implicitHeight: 42; radius: 10; color: ui.active
                Impl.IconImage { anchors.centerIn: parent; source: ui.ico("export"); color: ui.blue; width: 20; height: 20 }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Label { text: ui.t(reading?"Инструкция для агента":"Экспорт задания"); font.pixelSize: 20; font.bold: true }
                Muted { Layout.fillWidth: true; text: [ui.s.name,ui.s.active,ui.languageTitle(ui.s.source)+"  →  "+ui.languageTitle(ui.s.target)].join("    ") }
            }
            Btn { text: "×"; size: 22; flat: true; Layout.preferredWidth: 38; enabled: !busy
                  Accessible.name: ui.t("Закрыть"); onClicked: if (reading) reading=false; else ui.home() }
        }
        Rule {}
        RowLayout {
            visible: !reading; Layout.fillWidth: true; spacing: 12; enabled: !busy
            ColumnLayout {
                Layout.fillWidth: true
                Muted { text: ui.t("Формат данных") }
                Choice { id: format; skin: ui; Layout.fillWidth: true
                    model: [ui.t("JSONL для агента"),"XLIFF 2.1","CK3 YML"]; onActivated: sheet.refresh() }
            }
            ColumnLayout {
                Muted { text: ui.t("Какие строки") }
                Choice { id: scope; skin: ui; Layout.preferredWidth: 158
                    model: ["Остаток","Недостающие","Устаревшие","Все"].map(v=>ui.t(v)); onActivated: sheet.refresh() }
            }
            ColumnLayout {
                Muted { text: ui.t("Разбиение") }
                Choice { id: mode; skin: ui; Layout.preferredWidth: 238
                    model: ["По количеству ключей","По числу архивов","По объёму исходного текста"].map(v=>ui.t(v))
                    onActivated: { amount.text=["500","3","240000"][currentIndex]; sheet.refresh() } }
            }
            ColumnLayout {
                Muted { text: ui.t(["Ключей в архиве","Всего архивов","Символов в архиве"][mode.currentIndex]) }
                FormField { id: amount; objectName: "splitAmount"; skin: ui; Layout.preferredWidth: 146; text: "500"
                    validator: IntValidator { bottom: 1; top: 100000000 }
                    onEditingFinished: if (Number(text)!==pack.amount) sheet.refresh() }
            }
        }
        RowLayout {
            visible: !reading; Layout.fillWidth: true; spacing: 10
            Repeater {
                model: [ui.t("Ключей"),ui.t("Символов"),ui.t("Архивов ZIP"),ui.t("Данные"),ui.t("Сжато")]
                Rectangle {
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true; Layout.preferredWidth: 1; implicitHeight: sheet.height<700?62:78
                    color: ui.ghost; radius: 9
                    Muted { x: 12; y: 8; text: parent.modelData }
                    Label { x: 12; y: parent.height-41; height: 32; width: parent.width-20
                        font.pixelSize: 20; font.weight: Font.DemiBold; fontSizeMode: Text.HorizontalFit
                        color: parent.index===2?ui.blue:parent.index===4?ui.green:ui.ink
                        text: [ui.num(d.total),ui.num(pack.characters),ui.num(archives.length),sheet.size(pack.bytes),sheet.size(pack.compressed)][parent.index] }
                }
            }
        }
        RowLayout {
            visible: !reading
            Label { text: ui.t("Содержимое архивов"); Layout.fillWidth: true; font.pixelSize: 16; font.weight: Font.DemiBold }
            Muted { text: ui.t("Один архив можно отправить отдельно") }
        }
        Rectangle {
            visible: !reading; Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumHeight: 100
            radius: 8; color: ui.panel; border.color: ui.borderColor
            Rectangle {
                width: parent.width; height: 34; color: ui.ghost; radius: 6
                Row {
                    anchors.fill: parent; leftPadding: 14
                    Repeater {
                        model: [ui.t("Архив"),ui.t("Ключей"),ui.t("Символов исходника"),["JSONL","XLIFF","YML"][format.currentIndex],"ZIP"]
                        Cell { required property int index; required property string modelData
                            text: modelData; color: ui.muted; width: [238,96,189,125,124][index] }
                    }
                }
            }
            ListView {
                id: table; clip: true; anchors.fill: parent; anchors.topMargin: 35; anchors.bottomMargin: 2
                model: archives; ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    width: table.width-4; x: 2; height: 36; color: hover.hovered?ui.active:"transparent"
                    HoverHandler { id: hover }
                    Row {
                        anchors.fill: parent; leftPadding: 12
                        Cell { width: 238; text: modelData.name; font.weight: Font.DemiBold }
                        Cell { width: 96; text: ui.num(modelData.keys) }
                        Cell { width: 189; text: ui.num(modelData.characters)
                            Rectangle { y: parent.height-4; width: 160*modelData.characters/pack.maxCharacters; height: 3; color: ui.accent; radius: 2 } }
                        Cell { width: 125; text: sheet.size(modelData.bytes) }
                        Cell { width: 124; text: sheet.size(modelData.compressed) }
                    }
                    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: ui.borderColor }
                }
                Muted { anchors.centerIn: parent; visible: !table.count; text: ui.t(sheet.busy?"Расчёт…":"Нет строк для экспорта") }
            }
        }
        RowLayout {
            visible: !reading
            ColumnLayout {
                Layout.fillWidth: true
                Label { text: ui.t("Задание для агента"); font.weight: Font.DemiBold; font.pixelSize: 16 }
                Muted { Layout.fillWidth: true; text: ui.t("Передайте архивы и файл инструкции. Для импорта подойдут ZIP или отдельные файлы."); wrapMode: Text.WordWrap }
            }
            Btn { objectName: "viewPrompt"; text: ui.t("Показать инструкцию"); symbol: "lines"; Layout.preferredWidth: 210
                enabled: !busy && !!pack.prompt; onClicked: reading=true }
        }
        Item { Layout.fillHeight: true; visible: reading }
        Muted {
            visible: !reading
            Layout.fillWidth: true; maximumLineCount: 2; wrapMode: Text.WordWrap
            color: d.error?ui.red:ui.muted
            text: busy?ui.t("Подготовка…"):d.error||d.message||(!amount.acceptableInput?ui.t("Введите положительное число."):
                  ui.t("Размеры приблизительные. Инструкция сохраняется рядом с архивами."))
        }
        Rule {}
        RowLayout {
            Layout.fillWidth: true
            Btn { objectName: reading?"closePrompt":d.kind==="export"?"taskBack":""; enabled: !busy
                text: ui.t(reading?"К экспорту":"Назад"); symbol: "back"; onClicked: if (reading) reading=false; else ui.home() }
            Item { Layout.fillWidth: true }
            Btn { visible: !reading && mode.currentIndex===0; enabled: sheet.ready; text: ui.t("Без ZIP"); symbol: "folder"; onClicked: tasks.perform("export") }
            Btn {
                objectName: reading?"copyPrompt":"createArchives"; enabled: reading || sheet.ready; primary: true
                symbol: reading?"copy":""; Layout.preferredWidth: 220
                text: reading?ui.t("Копировать"):ui.t("Создать ZIP")+"    "+archives.length
                onClicked: {
                    if (reading) { prompt.selectAll(); prompt.copy(); prompt.deselect() }
                    else tasks.perform("archive")
                }
            }
        }
    }
    Rectangle {
            anchors.fill: parent; anchors.leftMargin: 22; anchors.rightMargin: 22
            anchors.topMargin: 100; anchors.bottomMargin: 90; visible: sheet.reading
            color: ui.ghost; radius: 8
            Flickable {
                anchors.fill: parent; anchors.margins: 12; clip: true
                boundsBehavior: Flickable.StopAtBounds
                flickableDirection: Flickable.VerticalFlick
                ScrollBar.vertical: ScrollBar {}
                TextArea.flickable: TextArea {
                    id: prompt; objectName: "promptBody"; text: pack.prompt||""; readOnly: true; selectByMouse: true
                    textFormat: TextEdit.PlainText; color: ui.ink; wrapMode: TextEdit.Wrap; font.pixelSize: 14
                    rightPadding: 18; background: null
                }
            }
    }
}
