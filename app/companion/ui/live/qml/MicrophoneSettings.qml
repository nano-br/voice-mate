import QtQuick

// Which microphone, and what it hears right now.
Column {
    id: microphone

    width: parent ? parent.width : 0

    Item {
        width: parent.width
        height: 88
        Meter {
            x: 18
            y: 12
            width: parent.width - 36
            height: 44
            colour: setup.heardYou ? Theme.mint : Theme.coral
        }
        Row {
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 10 }
            spacing: 7
            Icon { visible: setup.heardYou; anchors.verticalCenter: parent.verticalCenter; text: "\uE73E"; size: 13; color: Theme.mint }
            Words {
                text: setup.heardYou ? _("I can hear you!") : _("Say anything")
                color: setup.heardYou ? Theme.mint : Theme.soft
                font.pixelSize: 13
                font.weight: Font.DemiBold
                Accessible.role: Accessible.StatusBar
                Accessible.name: text
            }
        }
    }
    Setting {
        title: _("Microphone")
        about: choice.note
        Choice {
            id: choice
            label: parent.parent.title
            options: setup.microphones
            chosen: setup.values.input_device
            onPicked: function(value) { setup.values.input_device = value }
        }
    }
}
