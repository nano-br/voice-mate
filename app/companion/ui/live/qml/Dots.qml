import QtQuick

// Working on it.
Row {
    spacing: 4
    Repeater {
        model: 3
        Rectangle {
            id: dot
            required property int index
            width: 5; height: 5; radius: 2.5
            color: Theme.ink
            opacity: Theme.motion > 0 ? 0.25 : 0.6
            Loop {
                item: dot
                PauseAnimation { duration: dot.index * 160 }
                NumberAnimation { target: dot; property: "opacity"; to: 1; duration: 260; easing.type: Easing.OutQuad }
                NumberAnimation { target: dot; property: "opacity"; to: 0.25; duration: 420; easing.type: Easing.InQuad }
                PauseAnimation { duration: 480 - dot.index * 160 }
            }
        }
    }
}
