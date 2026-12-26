import QtQuick

// What is being said, large, one sentence at a time. A long speech of the person rolls up, line by line.
Item {
    id: captions

    property real letter: 30
    readonly property bool resting: speaker.who === ""
    readonly property real wanted: Math.max(letter * 2.6, now.implicitHeight)  // the height that it is going to

    implicitHeight: wanted
    Behavior on implicitHeight { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }

    Speaker {
        id: speaker
        property int rolled: 0
        letters: now.font
        across: captions.width
        onKeyChanged: {
            before.look(now.shown)
            leave.restart()
            enter.restart()
        }
        onGoneChanged: {
            if (gone > rolled) {
                before.look({ text: written(gone - 1), size: now.font.pixelSize, weight: now.font.weight, color: now.color })
                roll.line = now.implicitHeight / now.lineCount
                roll.restart()
            }
            rolled = gone
        }
    }
    // of the person every word has the same size: the ones that are there do not move when others come
    function sized(count) {
        return resting ? letter * 0.62 : speaker.who === "person" || count < 80 ? letter : count < 140 ? letter * 0.82 : letter * 0.70
    }

    component Words: Text {
        anchors.horizontalCenter: parent.horizontalCenter
        width: captions.width
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        textFormat: Text.StyledText
        lineHeight: 1.08
        font.family: Theme.display
    }
    Item {
        anchors { fill: parent; topMargin: -16; bottomMargin: -4 }
        clip: true  // a line comes and goes at the edges
        Item {
            y: 16
            width: parent.width
            Words {
                id: before
                opacity: 0
                Accessible.ignored: true
                function look(other) {
                    text = other.text
                    font.pixelSize = other.size
                    font.weight = other.weight
                    color = other.color
                }
            }
            Words {
                id: now
                property var shown: ({ text: "", size: 20, weight: Font.Medium, color: Theme.soft })
                function keep() { shown = { text: text, size: font.pixelSize, weight: font.weight, color: color } }
                text: captions.resting ? Theme.plain(stage.hint) : speaker.words
                onTextChanged: Qt.callLater(keep)
                onFontChanged: Qt.callLater(keep)
                font.pixelSize: captions.sized(speaker.plain.length)
                font.weight: captions.resting ? Font.Medium : Font.DemiBold
                color: captions.resting ? Theme.soft : Theme.ink
                transform: Translate { id: rise }
                Accessible.role: Accessible.StaticText
                Accessible.name: captions.resting ? stage.hint : speaker.plain
            }
        }
    }
    ParallelAnimation {
        id: enter
        NumberAnimation { target: now; property: "opacity"; from: 0; to: 1; duration: Theme.normal }
        NumberAnimation { target: rise; property: "y"; from: 14; to: 0; duration: Theme.normal * 1.4; easing.type: Easing.OutCubic }
    }
    ParallelAnimation {
        id: leave
        NumberAnimation { target: before; property: "opacity"; from: 0.7; to: 0; duration: Theme.quick }
        NumberAnimation { target: before; property: "y"; from: 0; to: -12; duration: Theme.quick }
    }
    ParallelAnimation {
        id: roll
        property real line: 0
        NumberAnimation { target: rise; property: "y"; from: roll.line; to: 0; duration: Theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { target: before; property: "y"; from: 0; to: -roll.line; duration: Theme.normal; easing.type: Easing.OutCubic }
        NumberAnimation { target: before; property: "opacity"; from: 1; to: 0; duration: Theme.normal }
    }
}
