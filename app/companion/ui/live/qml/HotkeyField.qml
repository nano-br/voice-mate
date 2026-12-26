import QtQuick
import QtQuick.Templates as T

// Click it, then press the new shortcut.
Item {
    id: field

    implicitWidth: 230
    width: parent && parent.stretch ? parent.stretch : implicitWidth
    implicitHeight: box.height

    T.AbstractButton {
        id: box
        width: parent.width - (clear.visible ? clear.width + 4 : 0)
        height: 40
        hoverEnabled: true
        focusPolicy: Qt.StrongFocus
        Accessible.name: _("Shortcut to talk") + ": " + (setup.chord || _("No shortcut"))
        onClicked: { forceActiveFocus(); setup.capture(true) }
        onActiveFocusChanged: if (!activeFocus) setup.capture(false)
        Keys.onPressed: function(event) {
            if (!setup.capturing) return
            setup.press(event.key, event.modifiers)
            event.accepted = true
        }
        Keys.onShortcutOverride: function(event) { event.accepted = setup.capturing }

        background: Rectangle {
            radius: 12
            color: setup.capturing ? Theme.glassStrong : box.hovered ? Theme.hover : Theme.glass
            border.width: setup.capturing || box.visualFocus ? 2 : 1
            border.color: setup.capturing ? Theme.coral : box.visualFocus ? Theme.ink : Theme.line
        }
        contentItem: Item {
            Row {
                anchors.centerIn: parent
                spacing: 5
                Repeater {
                    model: setup.chord === "" ? [] : setup.chord.split("+").filter(function(key) { return key !== "" })
                    Rectangle {
                        required property string modelData
                        width: key.implicitWidth + 16
                        height: 26
                        radius: 7
                        color: Theme.glassStrong
                        border.width: 1
                        border.color: Theme.line
                        Text {
                            id: key
                            anchors.centerIn: parent
                            text: parent.modelData
                            textFormat: Text.PlainText
                            color: Theme.ink
                            font.family: Theme.small
                            font.pixelSize: 12
                            font.weight: Font.DemiBold
                        }
                    }
                }
                Words {
                    anchors.verticalCenter: parent.verticalCenter
                    visible: setup.chord === ""
                    text: setup.capturing ? _("Press the new shortcut") : _("No shortcut")
                    color: Theme.soft
                }
            }
        }
    }
    IconButton {
        id: clear
        anchors { right: parent.right; verticalCenter: box.verticalCenter }
        visible: setup.chord !== "" && !setup.capturing
        size: 32
        glyph: "\uE711"
        glyphSize: 11
        label: _("No shortcut")
        onClicked: setup.values.talk_hotkey = ""
    }
}
