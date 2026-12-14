import QtQuick

Choice {
    id: destination
    required property var ui
    skin: ui
    property var info: ui.s.info || {}
    model: [ui.t("Внутри мода"),ui.t("Отдельный патч")]
    enabled: !!info.revision && !ui.s.busy && ui.s.game==="ck3"
    currentIndex: info.write_mode==="patch_mod"?1:0
    onActivated: index => {
        if (index !== (info.write_mode==="patch_mod"?1:0))
            bridge.saveOptions(index?"patch_mod":"in_mod", info.build_mode||"auto",info.mode||"inherit",info.guidance||"")
    }
}
