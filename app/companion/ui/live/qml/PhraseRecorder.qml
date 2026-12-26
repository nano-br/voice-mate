import QtQuick

// While a phrase is recorded: one circle for each time it is said.
Column {
    id: recorder

    readonly property bool done: setup.recording === "complete"

    visible: setup.recording !== "closed"
    spacing: 14

    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 16
        Repeater {
            model: setup.takesNeeded
            Item {
                id: take
                required property int index
                readonly property bool said: index < setup.takes
                readonly property bool now: index === setup.takes && setup.recording === "listening"
                width: 52
                height: 64
                Rectangle {  // what the microphone hears
                    anchors.centerIn: disc
                    visible: take.now
                    width: disc.width + 6 + pulse.heard * 26
                    height: width
                    radius: width / 2
                    color: Theme.alpha(Theme.coral, 0.22)
                }
                Rectangle {
                    id: disc
                    anchors.centerIn: parent
                    width: 46
                    height: 46
                    radius: 23
                    color: take.said ? Theme.mint : take.now ? Theme.alpha(Theme.coral, 0.30) : Theme.glass
                    border.width: take.now ? 2 : 1
                    border.color: take.said ? "transparent" : take.now ? Theme.coral : Theme.line
                    Behavior on color { ColorAnimation { duration: Theme.normal } }
                    Icon {
                        anchors.centerIn: parent
                        text: take.said ? "\uE73E" : "\uE720"
                        size: 17
                        color: take.said ? (Theme.dark ? "#10231A" : "#FFFFFF") : take.now ? Theme.ink : Theme.faint
                    }
                    scale: take.said ? 1 : take.now ? 1.06 : 0.94
                    Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
                }
            }
        }
    }
    Words {
        width: parent.width
        horizontalAlignment: Text.AlignHCenter
        text: setup.takeWords
        color: setup.takeFailed ? Theme.amber : Theme.ink
        font.pixelSize: 16
        font.weight: Font.DemiBold
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    Field {
        id: name
        anchors.horizontalCenter: parent.horizontalCenter
        visible: recorder.done
        width: Math.min(300, parent.width)
        label: _("Your phrase, in writing")
        hint: label
        kept: setup.takeName
        horizontalAlignment: TextInput.AlignHCenter
        onAccepted: setup.keepPhrase(text)
    }
    Row {
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 10
        PillButton { text: _("Cancel"); onClicked: setup.cancelRecording() }
        PillButton { visible: setup.recording === "paused"; main: true; text: _("Try again"); onClicked: setup.again() }
        PillButton { visible: recorder.done; main: true; text: _("Use this phrase"); onClicked: setup.keepPhrase(name.text) }
    }
}
