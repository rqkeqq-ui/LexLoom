import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Controls.impl as Impl
import QtQuick.Layouts

Rectangle {
    id: sheet
    required property var ui
    required property var controller
    readonly property var s: ui.s
    readonly property var plan: controller.plan
    readonly property bool advanced: !!s.advanced
    readonly property bool external: s.planProvider==="external_llm"
    readonly property string provider: ui.providerTitle(s.planProvider)
    function batchSummary() {
        const packed = !!options.web_pack || !!options.adaptive
        const count = external ? plan.parts : plan.requests
        const size = external ? plan.part_size : plan.batch
        const russian = ui.localeCode==="ru"
        let unit = ui.t(packed?"запросов, до":external?"частей по":"запросов по")
        let lines = ui.t(!packed && plan.batch===1?"строке":"строк")
        if (russian) {
            unit = packed ? ui.ruForm(count,"запрос, до","запроса, до","запросов, до")
                  : external ? ui.ruForm(count,"часть по","части по","частей по")
                  : ui.ruForm(count,"запрос по","запроса по","запросов по")
            lines = packed ? ui.ruForm(size,"строки","строк","строк")
                           : ui.ruForm(size,"строке","строки","строк")
        }
        return (packed?"≈ ":"")+ui.num(count)+" "+unit+" "+ui.num(size)+" "+lines+
               (packed && plan.workers===2?"    "+ui.t("по 2 одновременно"):"")
    }
    readonly property var options: s.planOptions||({})
    readonly property bool supportsTokens: ["openai","claude"].includes(s.planProvider)
    readonly property bool hasModel: supportsTokens || s.planProvider==="chatgpt"
    readonly property bool freeWeb: (s.planProvider||"").endsWith("_free")
    readonly property bool direct: !options.adaptive && !plan.glossary && !advanced && !external && s.game==="ck3"
    readonly property string method: freeWeb?ui.t("Бесплатно")+"    "+provider:
        external||s.planProvider==="chatgpt"?provider:(hasModel?"LLM API":"API")+"    "+provider
    function configure(changes) {
        let next=Object.assign({workers:1,response_tokens:0,use_memory:true,use_vanilla:false,use_external:true,model:""},options,changes)
        bridge.planOptions(next.model,next.workers,next.response_tokens,next.use_memory,next.use_vanilla,next.use_external)
    }
    readonly property string connection: external?ui.t("Без подключения"):s.planProvider==="chatgpt"?ui.t("Подписка ChatGPT"):
        (s.planProvider||"").endsWith("_free")?ui.t("Без ключа API"):ui.t("Свой ключ API")
    readonly property int batchLimit: s.batchLimit||1000
    readonly property string packMode: !options.web_pack?ui.t("По одной"):effectiveBatch===8?ui.t("Автоматически (до 8)"):ui.t("Вручную")+"  "+effectiveBatch
    readonly property int effectiveBatch: Math.min(s.planBatch||40,batchLimit)
    readonly property string batchHint: freeWeb?ui.t("Автоматически до 8 строк. Вручную можно выбрать до 30 в разделе «Пакеты». При повреждении границ пакет делится. Число запросов может увеличиться.")+" "+ui.t("Символов в пакете с разметкой")+" "+s.packChars:
        ui.t("Число строк в одном запросе. Сервис может разделить пакет из-за ограничения объёма.")+" "+ui.t("Лимит")+" "+batchLimit
    readonly property string providerHint: ui.t("Сервис, который получит выбранные строки после явного запуска. Выбор здесь меняет только это задание.")
    readonly property string scopeHint: ui.t("Выборка ключей из этого мода. Нажмите «Показать строки и файлы», чтобы проверить состав.")
    readonly property bool ready: controller.ready && !s.busy && plan.total>0
    readonly property bool needsModel: s.planProvider==="chatgpt" && plan.outbound>0 && !plan.model
    objectName: advanced?"advancedPlan":"quickPlan"
    width: Math.min(advanced?748:616,parent.width-22)
    height: Math.min(advanced?794:748,parent.height-16)
    color: ui.panel; border.color: ui.borderColor; radius: 13
    onVisibleChanged: if (!visible) { picker.close(); batchPopover.close(); instructions.close() }
    MouseArea { anchors.fill: parent }
    ProviderPicker { id: picker; ui: sheet.ui }
    component Caption: Text {
        color: ui.ink; font.family: "Segoe UI"; font.pixelSize: 13
        verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight; textFormat: Text.PlainText
    }
    component Btn: ControlButton { ui: sheet.ui; height: 36 }
    component Rule: Rectangle { width: parent.width; height: 1; color: ui.borderColor }
    component Pill: Rectangle {
        required property string label
        property bool highlight: false
        color: highlight?ui.active:ui.ghost; radius: 6
        width: Math.max(75,tag.implicitWidth+22); height: 23
        Caption { id: tag; anchors.centerIn: parent; text: parent.label; font.pixelSize: 12; color: parent.highlight?ui.blue:ui.muted }
    }
    component Help: Item {
        id: help
        required property string title
        required property string hint
        height: 24; width: Math.min(196,helpText.implicitWidth+24)
        Caption { id: helpText; height: parent.height; width: parent.width-22; text: ui.t(help.title); color: ui.muted }
        Rectangle {
            x: Math.min(helpText.implicitWidth+7,parent.width-16); anchors.verticalCenter: parent.verticalCenter
            width: 16; height: 16; radius: 8; color: ui.active
            Caption { anchors.centerIn: parent; text: "?"; color: ui.blue; font.bold: true; font.pixelSize: 11 }
        }
        HoverHandler { id: hover }
        HoverHint { skin: sheet.ui; hovered: hover.hovered; label: help.hint }
    }
    component Option: Item {
        id: opt
        required property string label
        required property string hint
        property string actionName: ""
        property string helpName: ""
        property alias value: field.text
        property bool actionable: true
        signal activated()
        width: parent.width; height: 40
        Help { objectName: opt.helpName; title: opt.label; hint: opt.hint; anchors.verticalCenter: parent.verticalCenter }
        AbstractButton {
            id: field; objectName: opt.actionName; x: 199; width: parent.width-x; height: 39
            hoverEnabled: true; onClicked: if (opt.actionable) opt.activated()
            background: Rectangle { radius: 6; color: opt.actionable && (field.hovered||field.visualFocus)?ui.ghost:"transparent" }
            contentItem: Caption { leftPadding: 6; rightPadding: 24; text: field.text; color: opt.actionable?ui.blue:ui.ink; font.pixelSize: 14 }
            Caption { anchors.right: parent.right; anchors.rightMargin: 7; height: parent.height; visible: opt.actionable; text: "›"; font.pixelSize: 22; color: ui.blue }
            HoverHint { skin: sheet.ui; hovered: field.hovered; label: opt.hint }
        }
        Rule { anchors.bottom: parent.bottom }
    }
    component Scope: Choice {
        skin: sheet.ui
        model: controller.captions.slice(0,s.planScope==="selected"?7:6).map(v=>ui.t(v))
        currentIndex: controller.groups.indexOf(s.planScope)
        onActivated: index => controller.update(controller.groups[index],s.planProvider,s.planBatch)
    }
    component Batch: TextField {
        height: 37; font.pixelSize: 14; leftPadding: 12; color: ui.ink
        text: String(sheet.effectiveBatch); selectByMouse: true; enabled: sheet.batchLimit>1
        validator: IntValidator { bottom: 1; top: sheet.batchLimit }
        background: Rectangle { radius: 7; color: ui.panel; border.color: parent.activeFocus?ui.blue:ui.borderColor }
        onEditingFinished: {
            if (acceptableInput && Number(text)!==sheet.effectiveBatch) bridge.replan(s.planScope,s.planProvider,Number(text))
            text=Qt.binding(()=>String(sheet.effectiveBatch))
        }
    }
    component Destination: Item {
        width: parent.width; height: 40
        Help { anchors.verticalCenter: parent.verticalCenter; title: "Куда сохранить"; hint: ui.t("Папка для последующей записи. Перевод сначала попадёт в черновик.") }
        WriteChoice { ui: sheet.ui; x: 200; y: 3; width: parent.width-x; height: 34 }
        Rule { anchors.bottom: parent.bottom }
    }
    Item {
        x: 22; y: 18; width: parent.width-44; height: 63
        Rectangle {
            y: 3; width: 40; height: 40; color: ui.active; radius: 10
            Impl.IconImage { anchors.centerIn: parent; source: ui.ico("translate"); color: ui.blue; width: 19; height: 19 }
        }
        Caption { x: 54; y: -3; text: ui.t(advanced?"Расширенный перевод":"Быстрый перевод"); font.pixelSize: 19; font.bold: true }
        Row {
            x: 54; y: 24; spacing: 10
            Caption { height: 23; width: Math.min(sheet.width-368,implicitWidth+16); text: s.name; color: ui.muted }
            Pill { label: s.active }
            Pill { highlight: true; label: ui.languageTitle(s.source)+" → "+ui.languageTitle(s.target) }
        }
        Btn { anchors.right: parent.right; y: 3; text: "×"; size: 23; width: 34; height: 34; onClicked: ui.cmd("home"); Accessible.name: ui.t("Закрыть") }
        Rule { anchors.bottom: parent.bottom }
    }
    ScrollView {
        id: body
        x: 22; y: 94; width: parent.width-44; height: parent.height-y-76
        contentWidth: availableWidth; contentHeight: advanced?611:576; clip: true
        Item {
            width: body.availableWidth; height: body.contentHeight
            Item {
                visible: !advanced; width: parent.width; height: 545
                Help { objectName: "scopeHelp"; title: "Какие строки переводить"; hint: scopeHint; width: parent.width }
                Scope { y: 30; width: parent.width }
                IncludePlaceholders { objectName: "quickPlaceholders"; ui: sheet.ui; anchors.right: parent.right }
                Row {
                    y: 86; width: parent.width; spacing: 10
                    Repeater {
                        model: ["total","reused","outbound"]
                        Rectangle {
                            required property int index
                            required property string modelData
                            width: (parent.width-20)/3; height: 78; radius: 9; color: ui.ghost
                            Caption { x: 13; y: 11; text: ui.t(["Выбрано","Готовые совпадения","К отправке"][parent.index]); color: ui.muted; font.pixelSize: 12 }
                            Caption { x: 13; y: 32; font.pixelSize: 22; font.weight: Font.DemiBold; text: ui.num(plan[parent.modelData]); color: [ui.ink,ui.green,ui.blue][parent.index] }
                        }
                    }
                }
                Column {
                    y: 177; width: parent.width
                    Option { label: "Ключи"; hint: scopeHint; value: ui.t("Показать строки и файлы"); enabled: ready; onActivated: controller.inspect() }
                    Option { label: "Способ перевода"; helpName: "providerHelp"; actionName: "quickProvider"; hint: providerHint; value: sheet.method; onActivated: picker.open() }
                    Option { visible: sheet.hasModel; actionName: "quickModel"; label: "Модель"; hint: ui.t("Изменить модель в параметрах задания"); value: plan.provider===s.planProvider && plan.model ? plan.model : ui.t("Укажите модель"); onActivated: bridge.planSettings() }
                    Option { visible: sheet.freeWeb; actionName: "webPack"; label: "Группировать строки"; hint: batchHint
                        value: sheet.packMode; onActivated: bridge.toggleWebPack() }
                    Option {
                        label: external?"Части":"Пакеты"; hint: batchHint; actionName: "batchSummary"
                        value: sheet.batchSummary()
                        actionable: sheet.batchLimit>1
                        onActivated: batchPopover.open()
                    }
                    Destination {}
                    Option { actionName: "quickSources"; label: "Готовые совпадения"; hint: ui.t("Настроить источники для этого перевода")
                             value: [sheet.options.use_glossary!==false?ui.t("Глоссарий")+" "+ui.num(plan.glossary||0):"",
                                     sheet.options.use_memory!==false?ui.t("Память"):"",
                                     sheet.options.use_vanilla?ui.t("Игра"):"",
                                     sheet.options.use_external!==false?ui.t("Связанные моды"):""].filter(Boolean).join("    ")||ui.t("Отключены")
                             onActivated: bridge.planSettings() }
                }
                Rectangle {
                    y: 440; width: parent.width; height: 77; radius: 9; color: ui.dark?"#18362e":"#eff8f3"
                    Caption { x: 14; y: 14; color: ui.green; text: ui.t(external?"Экспорт создаст задание для внешней LLM":direct?"«Перевести» применит перевод к выбранным строкам проекта.":"Предпросмотр перевода"); font.pixelSize: 14 }
                    Caption { x: 14; y: 42; text: ui.t(direct?"Для проверки выберите «В черновик». Запись в игру выполняется отдельно.":"Файлы игры останутся без изменений.") }
                }
            }
            ReplaceService {
                objectName: "replaceService"
                ui: sheet.ui; plan: sheet.plan; y: advanced?545:520
            }
            Item {
                visible: advanced; width: parent.width; height: 550
                AdaptiveSettings { ui: sheet.ui; anchors.right: parent.right; width: 210; height: 34 }
                Caption { y: 6; text: ui.t("Параметры перевода"); font.pixelSize: 16; font.weight: Font.DemiBold }
                Help { objectName: "advancedProviderHelp"; y: 46; width: 158; title: "Способ перевода"; hint: providerHint }
                AbstractButton {
                    id: setting; objectName: "advancedProvider"; y: 74
                    width: parent.width; height: 37; hoverEnabled: true
                    text: sheet.method; onClicked: picker.open()
                    contentItem: Caption { text: setting.text; leftPadding: 12; rightPadding: 30 }
                    background: Rectangle { radius: 7; color: setting.hovered?ui.ghost:ui.panel; border.color: setting.visualFocus?ui.accent:ui.borderColor }
                    Caption { x: parent.width-24; height: parent.height; text: "⌄"; color: ui.muted; font.pixelSize: 16 }
                }
                Help { y: 125; title: "Подключение"; hint: ui.t("Тип доступа к выбранному сервису") }
                Caption { y: 153; height: 37; text: sheet.connection }
                Help { x: (parent.width+18)/2; y: 125; title: sheet.hasModel?"Модель":"Доступ"; hint: ui.t("Используются настройки подключения API.") }
                Caption {
                    objectName: "serviceAccess"; visible: !sheet.hasModel
                    x: (parent.width+18)/2; y: 153; width: (parent.width-18)/2; height: 37
                    color: sheet.freeWeb?ui.green:ui.muted
                    text: ui.t(sheet.freeWeb?"Встроенный веб-перевод":external?"Обмен файлами":"Требуется ключ API")
                }
                FormField {
                    objectName: "planModel"; skin: ui; x: (parent.width+18)/2; y: 153; width: (parent.width-18)/2
                    visible: sheet.hasModel; enabled: visible
                    placeholderText: enabled && plan.provider===s.planProvider && plan.model ? plan.model:ui.t("Укажите модель")
                    text: sheet.options.model||""; maximumLength: 180
                    onEditingFinished: if (enabled) sheet.configure({model:text.trim()})
                }
                Row {
                    y: 208; width: parent.width; spacing: 16
                    Column {
                        width: (parent.width-32)/3; spacing: 6
                        Help { title: external?"Ключей в части":"Строк в пакете"; hint: batchHint; width: 144 }
                        Batch { objectName: "advancedBatch"; width: parent.width }
                    }
                    Column {
                        width: (parent.width-32)/3; spacing: 6
                        Help { title: "Одновременных запросов"; hint: sheet.freeWeb?ui.t("В пакетном режиме переводчики библиотеки translators поддерживают до двух запросов с паузой между запусками. Google Translate допускает один."):ui.t("От 1 до 8. Сервис может разрешать только один одновременный запрос."); width: parent.width }
                        Choice { objectName: "planWorkers"; width: parent.width; skin: ui
                            enabled: s.workerLimit>1
                            model: ["1","2","3","4","5","6","7","8"].slice(0,s.workerLimit||1)
                            currentIndex: Math.min(sheet.options.workers||1,s.workerLimit||1)-1
                            onActivated: index=>sheet.configure({workers:index+1}) }
                    }
                    Column {
                        width: (parent.width-32)/3; spacing: 6
                        visible: sheet.freeWeb
                        Help { title: "Группировать строки"; hint: batchHint }
                        Btn { width: parent.width; chosen: !!sheet.options.web_pack
                            text: sheet.packMode; onClicked: bridge.toggleWebPack() }
                    }
                    Column {
                        width: (parent.width-32)/3; spacing: 6
                        visible: sheet.supportsTokens
                        Help { title: "Лимит токенов на ответ"; hint: ui.t("Оставьте пустым для стандартного лимита провайдера."); width: parent.width }
                        FormField { objectName: "planTokens"; width: parent.width; skin: ui; enabled: supportsTokens
                            validator: IntValidator { bottom: 0; top: 128000 }
                            text: sheet.options.response_tokens?String(sheet.options.response_tokens):""
                            placeholderText: ui.t("Задаёт сервис")
                            onEditingFinished: if (enabled) sheet.configure({response_tokens:Number(text||0)}) }
                    }
                }
                Help { y: 297; title: "Какие строки отправить"; hint: scopeHint }
                IncludePlaceholders { objectName: "advancedPlaceholders"; ui: sheet.ui; y: 297; anchors.right: parent.right }
                Scope { y: 332; width: parent.width*0.49 }
                Btn { x: parent.width*0.52; y: 332; width: 219; symbol: "lines"; text: ui.t("Показать строки")+"  "+ui.num(plan.total); enabled: ready; onClicked: controller.inspect() }
                Help { y: 392; title: "Готовые совпадения"; hint: ui.t("В план включены безопасные совпадения из памяти. Непроверенные сервисные строки исключены.") }
                Row {
                    y: 420; width: parent.width; spacing: 12
                    component Reuse: CheckBox {
                        id: reuse
                        required property string option
                        required property string label
                        width: (parent.width-36)/4; height: 36; padding: 0
                        checked: !!sheet.options[option] || (sheet.options[option]===undefined && option!=="use_vanilla")
                        text: ui.t(label)
                        indicator: Rectangle {
                            anchors.verticalCenter: parent.verticalCenter; width: 17; height: 17; radius: 3
                            color: reuse.checked?ui.accent:ui.panel
                            border.color: reuse.checked||reuse.visualFocus?ui.accent:ui.muted
                            Caption { anchors.centerIn: parent; text: "✓"; color: "white"; visible: reuse.checked; font.bold: true }
                        }
                        contentItem: Caption { leftPadding: 26; text: reuse.text; color: reuse.enabled?ui.ink:ui.muted }
                        onToggled: { if (option==="use_glossary") { bridge.toggleGlossary(); return } let edit={}; edit[option]=checked; sheet.configure(edit) }
                    }
                    Reuse { objectName: "reuseGlossary"; option: "use_glossary"; label: "Глоссарий" }
                    Reuse { objectName: "reuseMemory"; option: "use_memory"; label: "Память переводов" }
                    Reuse { objectName: "reuseVanilla"; option: "use_vanilla"; label: "Строки игры"; enabled: !!s.gameAvailable }
                    Reuse { objectName: "reuseLinked"; option: "use_external"; label: "Связанные моды"; enabled: s.planScope!=="selected" }
                }
                Destination { y: 466 }
                Option { objectName: "instructionLine"; visible: sheet.hasModel || external; y: 506; label: "Инструкции для ИИ"; hint: ui.t("Открыть текст инструкций проекта"); value: ui.t("Из настроек проекта"); onActivated: instructions.open() }
            }
            Caption {
                y: advanced?572:548; width: parent.width; color: (s.planError||s.quickFailure)?ui.red:ui.muted
                text: s.planning?ui.t("Пересчёт плана…"):s.quickFailure||s.planError||((advanced?ui.t("К отправке")+" "+ui.num(plan.outbound)+"    "+ui.t("Запросы")+" "+ui.num(plan.requests)+"    ":"")+(external?ui.t("Данные не отправляются автоматически."):freeWeb?ui.t("Веб-сервис может временно ограничить частоту запросов."):s.planProvider==="chatgpt"?ui.t("Действуют лимиты подключённой подписки."):ui.t("Стоимость зависит от тарифа сервиса.")))
                HoverHandler { id: errorHover }
                HoverHint { skin: sheet.ui; hovered: errorHover.hovered; label: s.quickFailure||s.planError||"" }
            }
        }
    }
    Item {
        x: 22; width: parent.width-44; height: 73; anchors.bottom: parent.bottom
        Rule {}
        Btn {
            objectName: "advancedBack"; y: 16; width: 145; text: ui.t(advanced?"Назад":"Настроить…"); symbol: advanced?"back":""
            onClicked: advanced?bridge.planBack():bridge.planSettings()
        }
        Btn {
            objectName: "quickDraft"; visible: sheet.direct; width: 142; y: 16
            anchors.right: parent.right; anchors.rightMargin: 185
            text: ui.t("В черновик"); enabled: ready && !sheet.needsModel; onClicked: tasks.runQuick(false)
        }
        Btn {
            objectName: sheet.direct?"quickApply":"continuePlan"
            anchors.right: parent.right; y: 16; width: sheet.direct?174:194; primary: true
            text: ui.t(sheet.direct?(s.quickFailure?"Повторить":"Перевести"):s.game==="ck3"?"Перед запуском":"Закрыть")
            enabled: s.game!=="ck3"||(ready && !sheet.needsModel)
            onClicked: sheet.direct?tasks.runQuick(true):s.game==="ck3"?bridge.inspectPlan(-1):ui.cmd("home")
        }
    }
    Popup {
        id: batchPopover; width: sheet.options.web_pack?436:316; height: sheet.hasModel?158:sheet.options.web_pack?146:108; padding: 14; modal: true; focus: true
        anchors.centerIn: Overlay.overlay
        background: Rectangle { radius: 9; color: ui.panel; border.color: ui.borderColor }
        contentItem: Column {
            spacing: 12
            Help { title: external?"Ключей в части":"Строк на запрос"; hint: batchHint }
            AdaptiveSettings { ui: sheet.ui; width: parent.width; height: 36 }
            Caption {
                visible: !!sheet.options.web_pack
                width: parent.width; color: ui.muted
                text: ui.t("Символов в пакете с разметкой")+"  "+ui.num(s.packChars||0)+"    /    "+ui.num(s.packBytes||0)+" B"
            }
            Row {
                spacing: 10
                Batch { id: quantity; width: sheet.options.web_pack?108:142 }
                Btn { objectName:"packMaximum"; visible:!!sheet.options.web_pack; width:144
                    text:ui.t("Максимум")+"  "+sheet.batchLimit
                    onClicked:{
                        bridge.replan(s.planScope,s.planProvider,sheet.batchLimit)
                        batchPopover.close()
                    }
                }
                Btn { width: 136; text: ui.t("Готово"); primary: true; enabled: quantity.acceptableInput; onClicked: { quantity.editingFinished(); batchPopover.close() } }
            }
        }
    }
    Popup {
        id: instructions; width: Math.min(sheet.width-24,580); height: 360; padding: 20; modal: true; focus: true
        anchors.centerIn: Overlay.overlay
        background: Rectangle { radius: 10; color: ui.panel; border.color: ui.borderColor }
        contentItem: ScrollView {
            TextArea { text: s.info.guidance||ui.t("Нет инструкций"); color: ui.ink; readOnly: true; selectByMouse: true; wrapMode: TextEdit.Wrap; background: null }
        }
    }
}
