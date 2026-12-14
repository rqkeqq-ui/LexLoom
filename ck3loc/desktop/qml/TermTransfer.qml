import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl

Popup {
    id: box
    required property var ui
    readonly property var dataSet: termTransfer.data
    readonly property var counts: dataSet.counts || ({})
    readonly property bool exporting: operation.currentIndex === 1
    readonly property bool busy: ui.s.busy
    readonly property bool loaded: !!dataSet.file
    readonly property bool blocked: !!counts.invalid || (!!counts.conflict && policy.currentIndex === 1)
    property bool details: false
    property var languages: []
    parent: Overlay.overlay
    anchors.centerIn: Overlay.overlay
    width: 864; height: 609; padding: 22
    modal: true; focus: true
    closePolicy: busy ? Popup.NoAutoClose : Popup.CloseOnEscape
    Overlay.modal: Rectangle { color: "#550e1323" }
    background: Rectangle { radius: 12; color: box.ui.panel; border.color: box.ui.borderColor }
    function reset() { details=false; termTransfer.clear() }
    function importLabel(n) {
        if (n===undefined) return box.ui.t("Добавить")
        let unit=box.ui.localeCode==="ru" ? box.ui.ruForm(n,"термин","термина","терминов") :
                  n===1 ? "термин" : "терминов"
        return box.ui.t("Добавить")+" "+box.ui.num(n)+" "+box.ui.t(unit)
    }
    onAboutToShow: {
        reset()
        operation.currentIndex=0
        policy.currentIndex=0
        const codes=preferences.data.codes
        let pairs = [[ui.s.source,ui.s.target]]
        for (const a of codes) for (const b of codes)
            if (a!==b && (a!==ui.s.source || b!==ui.s.target)) pairs.push([a,b])
        languages=pairs
        pair.currentIndex=0
    }
    onClosed: reset()
    Connections { target: termTransfer; function onCompleted() { box.close() } }
    component LabelText: Text {
        font.family: "Segoe UI"; font.pixelSize: 12
        color: box.ui.muted; textFormat: Text.PlainText
        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
    }
    component Rule: Rectangle { width: 820; height: 1; color: box.ui.borderColor }
    component Btn: ControlButton { ui: box.ui; height: 36 }
    component Select: Choice {
        id: field
        width: 401; skin: box.ui
        indicator: Impl.IconImage {
            x: field.width-28; anchors.verticalCenter: parent.verticalCenter
            width: 18; height: 20; source: box.ui.ico("down"); color: box.ui.muted
        }
    }
    contentItem: Item {
        Rectangle {
            width: 40; height: 40; radius: 10; color: box.ui.active
            Impl.IconImage { anchors.centerIn: parent; width: 16; height: 16
                source: box.ui.ico("lines"); color: box.ui.blue }
        }
        LabelText { x: 54; y: -4; text: box.ui.t("Обмен терминами")
            font.pixelSize: 19; font.bold: true; color: box.ui.ink }
        LabelText { x: 54; y: 22; text: box.ui.t("Глоссарий") }
        Btn { x: 786; width: 32; height: 32; text: "×"; size: 22
            Accessible.name: box.ui.t("Закрыть"); enabled: !box.busy; onClicked: box.close() }
        Rule { y: 58 }
        Item {
            y: 77; width: 820; height: 148; enabled: !box.busy
            LabelText { text: box.ui.t("Операция") }
            Select {
                id: operation; objectName: "termOperation"; y: 22
                model: [box.ui.t("Импорт"),box.ui.t("Экспорт")]; onActivated: box.reset()
            }
            LabelText { x: 419; text: box.ui.t("Файл") }
            Btn {
                id: file; objectName: "termFile"; x: 419; y: 22; width: 401; height: 38
                text: box.dataSet.file || box.ui.t("Выбрать файл…")
                contentItem: LabelText { text: file.text; leftPadding: 12; rightPadding: 10
                    font.pixelSize: 13; color: box.loaded ? box.ui.ink : box.ui.blue }
                HoverHint { skin: box.ui; hovered: file.hovered && box.loaded; label: box.dataSet.path || "" }
                onClicked: {
                    let langs=box.languages[pair.currentIndex]
                    box.details=false
                    termTransfer.choose(box.exporting,langs[0],langs[1])
                }
            }
            LabelText { y: 85; text: box.ui.t("Пара") }
            Select {
                id: pair; y: 107
                model: box.languages.map(p=>box.ui.languageTitle(p[0])+" → "+box.ui.languageTitle(p[1]))
                onActivated: box.reset()
            }
            LabelText { x: 419; y: 85; text: box.ui.t("Конфликты"); visible: !box.exporting }
            Select {
                id: policy; objectName: "termPolicy"; x: 419; y: 107
                model: [box.ui.t("Пропустить"),box.ui.t("Остановить")]; visible: !box.exporting
            }
        }
        Item {
            y: 249; width: 820; height: 146; visible: !box.details
            LabelText { text: box.ui.t(box.exporting?"Записей":"Новые термины"); height: 48; width: 200; font.pixelSize: 13 }
            LabelText { objectName: "termNew"; x: 205; height: 48
                text: box.ui.num(box.exporting?box.dataSet.total:box.counts.new)
                color: box.ui.ink; font.pixelSize: 13; font.weight: Font.DemiBold }
            Rule { y: 44 }
            LabelText { y: 48; visible: !box.exporting; text: box.ui.t("Совпадения"); height: 48; width: 200; font.pixelSize: 13 }
            LabelText { y: 48; visible: !box.exporting; x: 205; height: 48; text: box.ui.num(box.counts.matching)
                color: box.ui.ink; font.pixelSize: 13; font.weight: Font.DemiBold }
            Rule { y: 92; visible: !box.exporting }
            LabelText { y: 96; visible: !box.exporting; text: box.ui.t("Конфликты"); height: 48; width: 200; font.pixelSize: 13 }
            LabelText { objectName: "termConflicts"; y: 96; visible: !box.exporting; x: 205; height: 48
                text: box.ui.num(box.counts.conflict); color: box.ui.ink; font.pixelSize: 13; font.weight: Font.DemiBold }
            Rule { y: 140; visible: !box.exporting }
        }
        ListView {
            objectName: "termRows"
            y: 249; width: 820; height: 146; clip: true; visible: box.details
            model: box.details ? box.dataSet.total || 0 : 0
            ScrollBar.vertical: ScrollBar {}
            delegate: LabelText {
                required property int index
                readonly property var entry: termTransfer.row(index)
                readonly property var row: entry.term || ({})
                width: 795; height: 32; font.pixelSize: 13
                color: entry.status==="invalid"?box.ui.red:entry.status==="conflict"?box.ui.amber:box.ui.ink
                text: [index+1,box.ui.t(({new:"Новые термины",matching:"Совпадения",conflict:"Конфликт",invalid:"Ошибка"})[entry.status]),
                       row.mod_id || box.ui.t("Все моды"),row.source_term,"→",row.target_term,
                       (entry.existing||[]).map(r=>"("+r.target_term+")").join(", "),row.note].join("     ")
                HoverHint { skin: box.ui; hovered: hover.hovered && parent.truncated; label: parent.text }
                HoverHandler { id: hover }
            }
        }
        Rectangle {
            y: 410; width: 820; height: 64; radius: 8; color: box.ui.active
            Rectangle { x: 14; y: 16; width: 14; height: 14; radius: 7; color: "transparent"; border.color: box.ui.blue }
            LabelText { x: 42; y: 11; width: 600; color: box.ui.blue; font.weight: Font.DemiBold; font.pixelSize: 13
                text: box.ui.t(box.busy?"Загрузка…":"Перед сохранением") }
            LabelText { x: 42; y: 34; width: 605; color: box.dataSet.error||box.blocked?box.ui.red:box.ui.ink
                text: box.dataSet.error || (box.counts.invalid ? box.ui.t("Ошибки")+"   "+box.counts.invalid+"    "+box.ui.t("Проверьте формат CSV и языковую пару.") :
                      box.exporting ? box.dataSet.path || box.ui.t("Выбрать файл…") : box.ui.t("Проверьте область применения и совпадения.")) }
            Btn { objectName: "termDetails"; x: 650; y: 14; width: 160; visible: box.loaded && !box.exporting
                text: box.ui.t(box.details?"Назад":"Подробности"); onClicked: box.details=!box.details }
        }
        Rule { y: 515 }
        Btn { y: 531; width: 145; text: box.ui.t("Закрыть"); enabled: !box.busy; onClicked: box.close() }
        Btn {
            objectName: "termCommit"; x: 570; y: 531; width: 250; primary: true
            enabled: box.loaded && !box.busy && !box.blocked && (box.exporting ? box.dataSet.total>0 : box.counts.new>0)
            text: box.exporting ? box.ui.t("Сохранить CSV") : box.importLabel(box.counts.new)
            onClicked: termTransfer.submit(policy.currentIndex===1)
        }
    }
}
