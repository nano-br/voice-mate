import QtQuick
import QtQuick.Templates as T

// The one button that matters: it opens the conversation, shows the sound of it and ends it.
T.AbstractButton {
    id: button

    property int size: 68
    readonly property bool on: stage.talking
    readonly property bool ends: on && (hovered || visualFocus)
    readonly property color a: Theme.tones[stage.tone][0]
    readonly property color b: Theme.tones[stage.tone][1]
    readonly property string label: on ? _("End the conversation") : _("Talk")

    implicitWidth: size
    implicitHeight: size
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: label
    onClicked: stage.talk()

    background: Item {
        Rectangle {
            anchors.centerIn: parent
            width: button.size + 10 + pulse.level * 30
            height: width
            radius: width / 2
            color: Theme.alpha(button.a, button.on ? 0.28 : 0.16)
        }
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            scale: button.pressed ? 0.94 : button.hovered ? 1.04 : 1
            Behavior on scale { NumberAnimation { duration: Theme.quick } }
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.lighter(button.off ? "#E9798A" : button.a, 1.18) }
                GradientStop { position: 1; color: button.b }
            }
            border.width: button.visualFocus ? 2 : 1
            border.color: button.visualFocus ? Theme.ink : "#30FFFFFF"
        }
    }
    readonly property bool off: stage.phase === "off" || stage.phase === "asleep"

    contentItem: Item {
        Icon {
            anchors.centerIn: parent
            text: button.ends ? "\uE711" : "\uE720"
            size: button.size * (button.ends ? 0.30 : 0.36)
            color: "#FFFFFF"
            opacity: button.on && !button.ends ? 0 : 1
            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
        }
        Row {
            anchors.centerIn: parent
            spacing: 4
            opacity: button.on && !button.ends ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: Theme.quick } }
            Repeater {
                model: [0.45, 0.8, 1.0, 0.72, 0.5]
                Rectangle {
                    required property real modelData
                    required property int index
                    anchors.verticalCenter: parent.verticalCenter
                    width: 4
                    radius: 2
                    color: "#FFFFFF"
                    height: 5 + button.size * 0.46 * modelData * Math.min(1, pulse.level * 1.25)
                                * (0.72 + 0.28 * Math.sin(pulse.time * 11 + index * 1.9))
                }
            }
        }
    }
    Tip { text: button.label; visible: button.hovered && !button.pressed }
}
