import QtQuick

// The controls, around the button that matters.
Item {
    id: dock

    property bool typing: false
    property bool panelOpen: false
    signal typingAsked()
    signal panelAsked()

    implicitWidth: 5 * 46 + 60
    implicitHeight: 76

    Glass {
        anchors.centerIn: parent
        width: parent.width
        height: 58
        radius: 29
    }
    Row {
        anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
        spacing: 2
        IconButton {
            size: 46
            glyph: "\uE765"
            label: _("Write instead of talking")
            lit: dock.typing
            litColour: Theme.ink
            onClicked: dock.typingAsked()
        }
        IconButton {
            size: 46
            glyph: stage.muted ? "\uEC54" : "\uE720"
            label: (stage.muted ? _("Unmute the microphone") : _("Mute the microphone")) + "  (Ctrl+M)"
            lit: stage.muted
            enabled: stage.talking
            onClicked: stage.mute(!stage.muted)
        }
    }
    TalkButton { anchors.centerIn: parent; size: 70 }
    Row {
        anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
        spacing: 2
        IconButton {
            size: 46
            glyph: "\uE8BD"
            label: _("The conversation in writing")
            lit: dock.panelOpen
            litColour: Theme.ink
            onClicked: dock.panelAsked()
        }
        IconButton {
            size: 46
            glyph: "\uEA99"
            label: _("New subject: forget this conversation")
            enabled: stage.lineRows.count > 0
            onClicked: stage.clear()
        }
    }
}
