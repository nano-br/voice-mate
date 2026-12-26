import QtQuick

// Minimise, maximise and close, where and how Windows shows them. Windows itself answers the mouse
// over the one in the middle, to offer its layouts.
Row {
    id: caption

    height: 34
    readonly property rect maximiseZone: visible ? Qt.rect(x + middle.x, y, middle.width, height) : Qt.rect(0, 0, 0, 0)

    component CaptionButton: Rectangle {
        id: button
        property string glyph
        property string label
        property bool danger: false
        property bool over: mouse.containsMouse
        signal clicked()
        width: 46
        height: caption.height
        color: !over ? "transparent" : danger ? (mouse.pressed ? "#B4271A" : "#C42B1C") : mouse.pressed ? Theme.press : Theme.hover
        Accessible.role: Accessible.Button
        Accessible.name: label
        Accessible.onPressAction: clicked()
        Icon {
            anchors.centerIn: parent
            text: button.glyph
            size: 10
            color: button.over && button.danger ? "white" : shell.active || button.over ? Theme.ink : Theme.faint
        }
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: button.clicked()
        }
    }

    CaptionButton { glyph: "\uE921"; label: _("Minimize"); onClicked: shell.minimise() }
    CaptionButton {
        id: middle
        glyph: shell.maximised ? "\uE923" : "\uE922"
        label: shell.maximised ? _("Restore") : _("Maximize")
        over: shell.overMaximise
        onClicked: shell.maximise()
    }
    CaptionButton { glyph: "\uE8BB"; label: _("Close"); danger: true; onClicked: shell.close() }
}
