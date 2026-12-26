import QtQuick
import QtQuick.Templates as T

T.AbstractButton {
    id: button

    property bool main: false
    property string glyph
    property color colour: Theme.coral

    implicitWidth: row.implicitWidth + 34
    implicitHeight: 38
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: text

    background: Rectangle {
        radius: height / 2
        opacity: button.enabled ? 1 : 0.45
        color: button.main ? (button.pressed ? Qt.darker(button.colour, 1.15) : button.hovered ? Qt.lighter(button.colour, 1.08) : button.colour)
                           : (button.pressed ? Theme.press : button.hovered ? Theme.hover : Theme.glass)
        border.width: button.visualFocus ? 2 : button.main ? 0 : 1
        border.color: button.visualFocus ? Theme.ink : Theme.line
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    contentItem: Item {
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 8
            Icon {
                visible: button.glyph !== ""
                anchors.verticalCenter: parent.verticalCenter
                text: button.glyph
                size: 14
                color: words.color
            }
            Text {
                id: words
                anchors.verticalCenter: parent.verticalCenter
                text: button.text
                textFormat: Text.PlainText
                color: !button.main ? Theme.ink
                     : button.colour.r * 0.30 + button.colour.g * 0.59 + button.colour.b * 0.11 > 0.55 ? "#241019" : "#FFFFFF"
                font.family: Theme.text
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
        }
    }
}
