import QtQuick

// Where the view is, on its right edge. It can be dragged, and the view goes with the keyboard.
Rectangle {
    id: bar

    property Flickable target
    property real inset: 5  // from the edge; less than 0 is outside
    readonly property real share: target.height / Math.max(1, target.contentHeight)
    readonly property real room: target.height - height - 16

    parent: target.parent
    x: target.x + target.width - width - inset
    y: target.y + 8 + room * (target.contentHeight > target.height ? target.contentY / (target.contentHeight - target.height) : 0)
    width: mouse.containsMouse || mouse.pressed ? 7 : 4
    height: (target.height - 16) * Math.max(share, Math.min(0.5, 36 / (target.height - 16)))
    radius: width / 2
    visible: share < 0.999
    color: Theme.press
    opacity: mouse.pressed || mouse.containsMouse ? 1 : target.moving ? 0.9 : 0.45
    Behavior on width { NumberAnimation { duration: Theme.quick } }
    Behavior on opacity { NumberAnimation { duration: Theme.normal } }

    readonly property Item held: Window.activeFocusItem
    onHeldChanged: {
        var above = held
        while (above && above !== target.contentItem) above = above.parent
        if (!above) return
        var top = held.mapToItem(above, 0, 0).y - 14, bottom = top + held.height + 28
        if (top < target.contentY) target.contentY = Math.max(0, top)
        else if (bottom > target.contentY + target.height) target.contentY = Math.min(top, target.contentHeight - target.height, bottom - target.height)
    }

    MouseArea {
        id: mouse
        anchors { fill: parent; leftMargin: -6; rightMargin: -5 }
        hoverEnabled: true
        preventStealing: true
        property real from: 0
        onPressed: from = mouseY
        onPositionChanged: {
            if (!pressed || bar.room <= 0) return
            var most = bar.target.contentHeight - bar.target.height
            bar.target.contentY = Math.max(0, Math.min(most, bar.target.contentY + (mouseY - from) / bar.room * most))
        }
    }
}
