import QtQuick
import QtQuick.Templates as T

T.Switch {
    id: toggle

    property string label

    implicitWidth: 46
    implicitHeight: 28
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: label

    indicator: Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: 46
        height: 26
        radius: 13
        opacity: toggle.enabled ? 1 : 0.45
        color: toggle.checked ? Theme.coral : toggle.hovered ? Theme.press : Theme.hover
        border.width: toggle.visualFocus ? 2 : toggle.checked ? 0 : 1
        border.color: toggle.visualFocus ? Theme.ink : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.quick } }
        Rectangle {
            x: 3 + toggle.visualPosition * (parent.width - width - 6)
            anchors.verticalCenter: parent.verticalCenter
            width: toggle.pressed ? 24 : 20
            height: 20
            radius: 10
            color: toggle.checked || Theme.dark ? "#FFFFFF" : Theme.soft
            Behavior on x { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
            Behavior on width { NumberAnimation { duration: Theme.quick } }
        }
    }
}
