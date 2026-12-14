import QtQuick
import QtQuick.Layouts

Text {
    required property var skin
    required property var form
    required property bool original
    required property bool gallery
    required property bool updating
    required property var versions
    Layout.fillWidth:true
    wrapMode:Text.Wrap
    textFormat:Text.PlainText
    color:skin.ink
    font.family:"Segoe UI"
    font.pixelSize:13
    text: {
        const parts = form.metadata?.database ? ["Community Database "+form.metadata.database] : []
        if (original && form.metadata?.original)
            parts.push(skin.t("Оригинал")+" "+form.metadata.original)
        parts.push(["Translation"].concat(versions).join(", "))
        if (gallery) parts.push(skin.t("Иллюстрация для галереи"))
        const summary = skin.t("При совместимом сеансе Steam LexLoom автоматически применит выбранные зависимости и метки, а также добавит кадр при наличии.")
        const changes = []
        if (updating) {
            changes.push(skin.t("Выбранные версии заменят прежние."))
            if (!original && form.metadata?.original)
                changes.push(skin.t("LexLoom уберёт зависимость от оригинала в Workshop."))
        }
        return [summary,parts.join("      "),changes.join(" ")].filter(Boolean).join("\n")
    }
}
