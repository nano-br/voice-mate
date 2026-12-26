import QtQuick

// What the microphone hears, as it comes.
Item {
    id: meter

    property int bars: 36
    property color colour: Theme.coral
    property var levels: []
    property real since: 0

    implicitWidth: 230
    implicitHeight: 40
    Accessible.ignored: true

    Connections {
        target: pulse
        enabled: meter.visible
        function onMoved() {
            if (pulse.time - meter.since < 0.055) return
            meter.since = pulse.time
            meter.levels = [pulse.heard].concat(meter.levels.slice(0, meter.bars - 1))
        }
    }
    Repeater {
        model: meter.bars
        Rectangle {
            required property int index
            readonly property real level: meter.levels[index] || 0
            readonly property real place: meter.width / meter.bars
            x: meter.width - (index + 1) * place
            anchors.verticalCenter: parent.verticalCenter
            width: Math.max(2, place * 0.52)
            height: Math.max(width, level * meter.height)
            radius: width / 2
            color: meter.colour
            opacity: (0.25 + 0.75 * Math.min(1, level * 1.6)) * (1 - index / meter.bars * 0.7)
        }
    }
}
