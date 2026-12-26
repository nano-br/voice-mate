import QtQuick

// A line of the conversation.
Item {
    id: line

    required property int id
    required property string who
    required property string text
    required property bool cut
    readonly property bool mine: who === "person"

    implicitHeight: bubble.height

    Rectangle {
        id: bubble
        anchors.right: line.mine ? parent.right : undefined
        width: Math.min(words.implicitWidth + 28, line.width * 0.88)
        height: words.height + 20
        radius: 16
        color: line.mine ? Theme.alpha(Theme.tones.hearing[0], Theme.dark ? 0.26 : 0.16) : Theme.glass
        border.width: 1
        border.color: Theme.line
        TextEdit {
            id: words
            x: 14; y: 10
            width: Math.min(implicitWidth, line.width * 0.88 - 28)
            text: line.cut ? line.text + "…" : line.text
            readOnly: true
            selectByMouse: true
            selectionColor: Theme.alpha(Theme.coral, 0.45)
            color: Theme.ink
            wrapMode: TextEdit.Wrap
            font.family: Theme.text
            font.pixelSize: 14
            Accessible.name: (line.mine ? _("You") : stage.name) + ": " + line.text
        }
    }
}
