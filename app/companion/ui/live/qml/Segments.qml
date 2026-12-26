import QtQuick
import QtQuick.Templates as T

// Two or three views to choose from. Where there is little room, they stand closer together.
Glass {
    id: segments

    property string label  // what is chosen here, for a screen reader
    property var names: []
    property int current: 0
    signal picked(int index)
    readonly property real most: parent && parent.stretch ? parent.stretch : 4000
    readonly property real letters: {
        var sum = 0
        for (var at = 0; at < buttons.count; at++) if (buttons.itemAt(at)) sum += buttons.itemAt(at).letters
        return sum
    }
    readonly property real spare: Math.max(8, Math.min(28, (most - 6 - letters) / Math.max(1, buttons.count)))
    readonly property real squeeze: Math.min(1, (most - 6 - spare * buttons.count) / Math.max(1, letters))

    implicitWidth: row.implicitWidth + 6
    implicitHeight: 36
    radius: 18

    Rectangle {
        id: thumb
        readonly property Item over: buttons.count > segments.current ? buttons.itemAt(segments.current) : null
        x: 3 + (over ? over.x : 0)
        y: 3
        width: over ? over.width : 0
        height: parent.height - 6
        radius: height / 2
        color: Theme.glassStrong
        border.width: 1
        border.color: Theme.line
        Behavior on x { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
    }
    Row {
        id: row
        x: 3
        height: parent.height
        Repeater {
            id: buttons
            model: segments.names
            T.AbstractButton {
                id: button
                required property int index
                required property string modelData
                readonly property real letters: words.implicitWidth
                width: letters * segments.squeeze + segments.spare
                height: segments.height
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.role: Accessible.PageTab
                Accessible.name: segments.label !== "" ? segments.label + ": " + modelData : modelData
                Accessible.selectable: true
                Accessible.selected: segments.current === index
                onClicked: segments.picked(index)
                contentItem: Text {
                    id: words
                    text: button.modelData
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: segments.current === button.index || button.hovered ? Theme.ink : Theme.soft
                    font.family: Theme.text
                    font.pixelSize: 13
                    font.weight: Font.DemiBold
                    font.underline: button.visualFocus
                }
            }
        }
    }
}
