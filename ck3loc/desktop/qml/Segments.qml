import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: bar
    required property var values
    required property var skin
    property int total: Object.values(values).reduce((a,b)=>a+b,0)
    property var paletteMap: ({llm:"#367a58",service:"#428c90",manual:"#636fae",native:"#8865a3",vanilla:"#8865a3",external_mod:"#447cb7",unknown:"#797a85",stale:"#a77731",placeholder:"#be7440",invalid:"#b55a5e",missing:"#b55a5e"})
    color: "transparent"; radius: 5; clip: true
    Row {
        anchors.fill: parent
        Repeater {
            model: Object.keys(bar.paletteMap).filter(k=>bar.values[k]>0)
            Rectangle {
                id: segment
                required property string modelData
                property int count: bar.values[modelData] || 0
                property string percent: bar.skin.coverage(count,bar.total)
                property string amount: bar.skin.num(count)
                height: bar.height; width: bar.width*count/Math.max(1,bar.total)
                color: bar.paletteMap[modelData]
                topLeftRadius: x===0?5:0; bottomLeftRadius: topLeftRadius
                topRightRadius: x+width>=bar.width-0.1?5:0; bottomRightRadius: topRightRadius
                Text { anchors.centerIn: parent; color: "white"; font.family: "Segoe UI"; font.pixelSize: 11; font.weight: Font.DemiBold
                       visible: implicitWidth+5<parent.width
                       text: bar.skin.s.coverageFormat==="numbers"?parent.amount:
                             bar.skin.s.coverageFormat==="both" && parent.width>measure.width+5?measure.text:parent.percent
                       TextMetrics { id: measure; font: caption.font; text: segment.percent+" ("+segment.amount+")" }
                       id: caption }
                HoverHandler { id: hover }
                HoverHint {
                    skin: bar.skin; hovered: hover.hovered
                    label: (bar.skin.sourceNames[parent.modelData]||bar.skin.t("Неизвестно"))+"   "+parent.amount+"   "+parent.percent
                }
            }
        }
    }
}
