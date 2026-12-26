import QtQuick

// What it is doing now, and how to see it.
Item {
    id: header

    property int spare: 0  // on the right, for the window's own buttons
    readonly property real free: buttons.x  // up to here nothing answers the mouse
    readonly property real room: buttons.x - 10  // what the pill may take
    property bool guided: false  // the first meeting: nothing else to do meanwhile
    property bool settled: true  // until the first picture nothing glides
    signal settingsAsked()
    signal skipped()

    implicitHeight: 44

    Glass {
        id: pill
        visible: header.room > 46 + Math.min(named.implicitWidth, 60)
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
                width: Math.min(implicitWidth, header.room - 46)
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
                visible: !header.guided && 46 + named.width + 9 + implicitWidth <= header.room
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
