import QtQuick

// The room: soft lights in the colours of the moment, and the sound travelling through them.
ShaderEffect {
    id: aurora

    property point middle: Qt.point(width / 2, height / 2)  // of the fox, in this item
    property real foxSide: height * 0.6
    property real floorY: height * 0.7
    readonly property var tone: Theme.tones[stage.tone]

    property real time: pulse.time
    property real dark: Theme.dark ? 1 : 0
    property real shift: pulse.waveShift
    property vector2d size: Qt.vector2d(Math.max(1, width), Math.max(1, height))
    property vector2d centre: Qt.vector2d(middle.x / Math.max(1, width), middle.y / Math.max(1, height))
    property real reach: foxSide / Math.max(1, height)
    property real floorLine: floorY / Math.max(1, height)
    property color base: Theme.base
    property color lightA: tone[0]
    property color lightB: tone[1]
    property matrix4x4 wavesOut: pulse.wavesOut
    property matrix4x4 wavesIn: pulse.wavesIn

    blending: false
    // nothing in it is small: with a few of its points it looks the same, but for the grain
    readonly property int coarse: pace.ease < 2 ? 4 : 6
    layer.enabled: pace.ease > 0
    layer.smooth: true
    layer.textureSize: Qt.size(Math.ceil(width / coarse), Math.ceil(height / coarse))
    fragmentShader: "../shaders/aurora.frag.qsb"

    Behavior on lightA { ColorAnimation { duration: Theme.slow * 1.6 } }
    Behavior on lightB { ColorAnimation { duration: Theme.slow * 1.6 } }
    Behavior on base { ColorAnimation { duration: Theme.normal } }
}
