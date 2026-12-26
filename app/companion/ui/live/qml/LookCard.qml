import QtQuick
import QtQuick.Templates as T

// A small desktop with the companion in it, alive.
T.AbstractButton {
    id: card

    required property var look  // {value, name}
    readonly property bool small: look.value === "floating"  // on the taskbar, not in a window
    readonly property bool chosen: setup.values.look === look.value
    property Item fox

    implicitHeight: desk.height + name.implicitHeight + 28
    text: look.name
    onClicked: setup.values.look = look.value
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.role: Accessible.RadioButton
    Accessible.checkable: true
    Accessible.checked: chosen
    Accessible.name: text

    background: Rectangle {
        radius: 18
        color: card.pressed ? Theme.press : card.hovered ? Theme.hover : Theme.glass
        border.width: card.chosen || card.visualFocus ? 2 : 1
        border.color: card.visualFocus ? Theme.ink : card.chosen ? Theme.coral : Theme.line
    }
    contentItem: Item {
        Rectangle {
            id: desk
            x: 8
            y: 8
            width: parent.width - 16
            height: width * 0.60
            radius: 11
            clip: true
            gradient: Gradient {
                GradientStop { position: 0; color: "#5B7FB8" }
                GradientStop { position: 1; color: "#8FA9CF" }
            }
            Rectangle {  // the window
                visible: !card.small
                anchors.centerIn: parent
                width: parent.width * 0.72
                height: parent.height * 0.78
                radius: 7
                gradient: Gradient {
                    GradientStop { position: 0; color: "#241C38" }
                    GradientStop { position: 1; color: "#5A3557" }
                }
            }
            Rectangle {  // the taskbar
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                height: Math.round(parent.height * 0.10)
                color: "#E6202634"
                Row {
                    anchors.centerIn: parent
                    spacing: 4
                    Repeater { model: 4; Rectangle { width: 7; height: 7; radius: 2; color: ["#6FB1FF", "#FFC46B", "#7FE0B4", "#FF8A80"][index] } }
                }
            }
            ShaderEffectSource {
                readonly property real side: parent.height * (card.small ? 0.62 : 0.64)
                sourceItem: card.fox
                visible: card.fox !== null
                live: card.visible
                height: side
                width: card.fox ? side * card.fox.width / card.fox.height : side
                x: card.small ? parent.width - width * 0.86 : (parent.width - width) / 2
                y: card.small ? parent.height * 0.90 - height * 0.965 : parent.height * 0.86 - height
            }
        }
        Row {
            anchors { horizontalCenter: parent.horizontalCenter; top: desk.bottom; bottom: parent.bottom }
            spacing: 7
            Icon { visible: card.chosen; anchors.verticalCenter: parent.verticalCenter; text: "\uE73E"; size: 12; color: Theme.coral }
            Words {
                id: name
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(plain.advanceWidth + 1, desk.width - 19)
                horizontalAlignment: Text.AlignHCenter
                text: card.text
                font.pixelSize: 13
                font.weight: Font.DemiBold
                TextMetrics { id: plain; font: name.font; text: card.text }
            }
        }
    }
}
