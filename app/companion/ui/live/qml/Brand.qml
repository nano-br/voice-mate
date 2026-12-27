import QtQuick

// The signature of VoiceMate: the wave and the head of its logo, measured in app/companion/ui/icons.py, and its
// name. The head moves a little while the companion speaks: the mark is what talks.
Row {
    id: brand

    property real size: 18  // of the symbol, in height
    property real letter: 15
    property bool named: true
    readonly property real unit: size / mark.height
    readonly property real bob: stage.phase === "speaking" && Theme.motion > 0 ? Math.min(2, pulse.level * 4) : 0

    spacing: 8
    Accessible.role: Accessible.StaticText
    Accessible.name: "VoiceMate"

    Item {
        anchors.verticalCenter: parent.verticalCenter
        width: mark.width * brand.unit
        height: brand.size

        Canvas {
            id: wave
            anchors.fill: parent
            readonly property color ink: Theme.ink
            onInkChanged: requestPaint()
            onWidthChanged: requestPaint()
            onPaint: {
                const c = getContext("2d")
                c.reset()
                c.scale(brand.unit, brand.unit)
                c.strokeStyle = ink
                c.lineWidth = mark.stroke
                c.lineCap = "round"
                c.lineJoin = "round"
                c.beginPath()
                c.moveTo(mark.wave[0][0], mark.wave[0][1])
                for (let i = 1; i < mark.wave.length; i++) c.lineTo(mark.wave[i][0], mark.wave[i][1])
                c.stroke()
            }
        }
        Rectangle {
            width: mark.radius * 2 * brand.unit
            height: width
            radius: width / 2
            x: mark.head[0] * brand.unit - width / 2
            y: mark.head[1] * brand.unit - height / 2 - brand.bob
            color: mark.coral
        }
    }
    Text {
        visible: brand.named
        anchors.verticalCenter: parent.verticalCenter
        text: "VoiceMate"
        textFormat: Text.PlainText
        color: Theme.ink
        font.family: Theme.text
        font.pixelSize: brand.letter
        font.weight: Font.DemiBold
        Accessible.ignored: true
    }
}
