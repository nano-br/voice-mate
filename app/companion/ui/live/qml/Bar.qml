import QtQuick

// How far something is.
Rectangle {
    id: bar

    property real share: 0

    implicitWidth: 230
    implicitHeight: 6
    radius: height / 2
    color: Theme.press
    Accessible.role: Accessible.ProgressBar
    Accessible.name: Math.round(share * 100) + "%"

    Rectangle {
        width: Math.max(height, parent.width * bar.share)
        height: parent.height
        radius: height / 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.tones.speaking[1] }
            GradientStop { position: 1; color: Theme.coral }
        }
        Behavior on width { NumberAnimation { duration: Theme.normal } }
    }
}
