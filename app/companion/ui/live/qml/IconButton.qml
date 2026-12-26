import QtQuick
import QtQuick.Templates as T

// A round button with a glyph. `label` is its tip and what a screen reader says.
T.AbstractButton {
    id: button

    property string glyph
    property string label
    property int size: 44
    property int glyphSize: size * 0.42
    property bool lit: false  // it is on
    property color litColour: Theme.coral
    property bool plain: true  // no glass behind it

    implicitWidth: size
    implicitHeight: size
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: label

    background: Rectangle {
        radius: height / 2
        color: button.lit ? Theme.alpha(button.litColour, Theme.dark ? 0.22 : 0.16)
             : button.pressed ? Theme.press
             : button.hovered ? Theme.hover
             : button.plain ? "transparent" : Theme.glass
        border.width: button.visualFocus ? 2 : button.plain && !button.lit ? 0 : 1
        border.color: button.visualFocus ? Theme.ink : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    contentItem: Icon {
        text: button.glyph
        size: button.glyphSize
        color: !button.enabled ? Theme.faint : button.lit ? button.litColour : button.hovered ? Theme.ink : Theme.soft
        scale: button.pressed ? 0.88 : 1
        Behavior on scale { NumberAnimation { duration: Theme.quick } }
    }
    Tip {
        text: button.label
        visible: button.label !== "" && (button.hovered || button.visualFocus) && !button.pressed
    }
}
