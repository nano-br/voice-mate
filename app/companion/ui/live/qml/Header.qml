import QtQuick

// What it is doing now, and how to see it.
Item {
    id: header

    property int spare: 0  // on the right, for the window's own buttons
    readonly property real free: buttons.x  // up to here nothing answers the mouse
    readonly property real room: buttons.x - 10  // what the pill may take
    property bool guided: false  // the first meeting: nothing else to do meanwhile
    property bool settled: true  // until the first picture nothing glides
    property real grow: 1  // of the signature, on a large screen
    property real middle: width / 2  // of the fox, where the signature greets the first time
    property bool hailing: false
    signal settingsAsked()
    signal skipped()

    implicitHeight: 44

    readonly property real wordy: brand.wide + 17 + 46 + Math.min(named.implicitWidth, 60)
    readonly property real spared: room - brand.width - 17  // what the pill may take beside the signature

    function hail() {
        if (!guided || Theme.motion === 0 || width < 700) return  // no room to stand in the middle
        hailing = true
        greeting.restart()
    }
    onGuidedChanged: hail()
    Component.onCompleted: hail()
    Timer { id: greeting; interval: 1800; onTriggered: header.hailing = false }

    Brand {
        id: brand
        readonly property real wide: (mark.width / mark.height * size) + 8 + letter * 4.9
        named: header.room >= header.wordy
        size: 18 * header.grow
        letter: 15 * header.grow
        x: header.hailing ? header.middle - width / 2 : 0
        anchors.verticalCenter: parent.verticalCenter
        scale: header.hailing ? 1.8 : 1
        transformOrigin: Item.Center
        Behavior on x { enabled: !header.hailing; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
        Behavior on scale { enabled: !header.hailing; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
    }
    Rectangle {
        id: parting
        x: brand.width + 8
        anchors.verticalCenter: parent.verticalCenter
        width: 1
        height: 18 * header.grow
        color: Theme.line
        visible: pill.visible
    }

    Glass {
        id: pill
        x: brand.width + 17
        visible: header.spared > 46 + Math.min(named.implicitWidth, 60)
        anchors.verticalCenter: parent.verticalCenter
        width: row.implicitWidth + 28
        height: 34
        radius: 17
        Behavior on width { enabled: header.settled; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }

        Row {
            id: row
            x: 13
            anchors.verticalCenter: parent.verticalCenter
            spacing: 9
            Item {
                anchors.verticalCenter: parent.verticalCenter
                width: 9; height: 9
                Rectangle {
                    anchors.centerIn: parent
                    width: 9 + pulse.level * 11
                    height: width
                    radius: width / 2
                    color: Theme.alpha(dot.color, 0.35)
                }
                Rectangle {
                    id: dot
                    anchors.fill: parent
                    radius: 4.5
                    color: stage.trouble !== "" ? Theme.amber : Theme.dark ? Theme.tones[stage.tone][2] : Theme.tones[stage.tone][0]
                    Behavior on color { ColorAnimation { duration: Theme.normal } }
                }
            }
            Text {
                id: named
                width: Math.min(implicitWidth, header.spared - 46)
                elide: Text.ElideRight
                text: stage.name
                textFormat: Text.PlainText
                color: Theme.ink
                font.family: Theme.text
                font.pixelSize: 13
                font.weight: Font.DemiBold
                Accessible.ignored: true
            }
            Text {  // in a narrow window the colour says it, and so do the words in the middle
                visible: !header.guided && brand.named && 46 + named.width + 9 + implicitWidth <= header.spared
                text: stage.status
                textFormat: Text.PlainText
                color: Theme.soft
                font.family: Theme.text
                font.pixelSize: 13
                Accessible.role: Accessible.StatusBar
                Accessible.name: stage.name + ": " + text
            }
        }
    }

    Row {
        id: buttons
        anchors { right: parent.right; rightMargin: header.spare; verticalCenter: parent.verticalCenter }
        spacing: 2
        IconButton {
            visible: header.guided
            size: 36
            glyph: welcome.aloud ? "\uE767" : "\uE74F"
            label: welcome.aloud ? _("Only move the mouth") : _("Speak aloud")
            onClicked: welcome.speak(!welcome.aloud)
        }
        PillButton {
            visible: header.guided
            implicitHeight: 34
            text: _("Skip")
            onClicked: header.skipped()
        }
        IconButton {
            visible: !header.guided
            size: 36
            glyph: "\uE8A7"
            label: _("Keep it small, over the other windows")
            onClicked: shell.show("floating")
        }
        IconButton {
            visible: !header.guided
            size: 36
            glyph: shell.look === "full" ? "\uE73F" : "\uE740"
            label: shell.look === "full" ? _("Leave full screen") : _("Full screen")
            onClicked: shell.show(shell.look === "full" ? "window" : "full")
        }
        IconButton {
            visible: !header.guided
            size: 36
            glyph: "\uE713"
            label: _("Settings")
            onClicked: header.settingsAsked()
        }
    }
}
