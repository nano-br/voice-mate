import QtQuick
import QtQuick.Templates as T

// From less to more, with a word for each end.
Item {
    id: slide

    property string label
    property string low
    property string high
    property alias from: slider.from
    property alias to: slider.to
    property real chosen
    signal picked(real value)

    implicitWidth: 230
    width: parent && parent.stretch ? parent.stretch : implicitWidth
    implicitHeight: ends.visible ? 44 : 28

    T.Slider {
        id: slider
        width: parent.width
        height: 28
        hoverEnabled: true
        focusPolicy: Qt.TabFocus
        value: slide.chosen
        stepSize: (to - from) / 20
        Accessible.name: slide.label
        onMoved: slide.picked(value)

        background: Rectangle {
            x: 9
            anchors.verticalCenter: parent.verticalCenter
            width: slider.width - 18
            height: 4
            radius: 2
            color: Theme.press
            Rectangle { width: slider.visualPosition * parent.width; height: 4; radius: 2; color: Theme.coral }
        }
        handle: Rectangle {
            x: slider.visualPosition * (slider.width - width)
            anchors.verticalCenter: parent.verticalCenter
            width: 18
            height: 18
            radius: 9
            scale: slider.pressed ? 1.2 : slider.hovered ? 1.1 : 1
            color: "#FFFFFF"
            border.width: slider.visualFocus ? 3 : 1
            border.color: slider.visualFocus ? Theme.ink : Theme.dark ? "#33000000" : Theme.line
            Behavior on scale { NumberAnimation { duration: Theme.quick } }
        }
    }
    Item {
        id: ends
        visible: slide.low !== ""
        x: 4
        y: 27
        width: parent.width - 8
        component End: Text {
            textFormat: Text.PlainText
            color: Theme.faint
            font.family: Theme.small
            font.pixelSize: 12
            Accessible.ignored: true
        }
        End { text: slide.low }
        End { anchors.right: parent.right; text: slide.high }
    }
}
