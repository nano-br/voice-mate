import QtQuick

// The phrase that calls it: recorded, and then tried.
Step {
    id: step

    readonly property bool trying: welcome.named && !welcome.called

    title: welcome.called ? _("It works!") : welcome.named ? _("Now call me") : _("Call me your way")
    words: welcome.called ? _("Whenever you say “{phrase}”, I come.").replace("{phrase}", setup.lastPhrase)
        : welcome.named ? _("Say “{phrase}”, the way you say it every day.").replace("{phrase}", setup.lastPhrase)
        : _("Choose two or more words that you don't say all the time, like “{example}”. You say them four times, and I learn the sound of your voice.").replace("{example}", _("Hey {name}").replace("{name}", setup.name))
    onward: welcome.named ? _("Go on") : _("Not now")
    eager: welcome.called

    Glass {
        width: parent.width
        height: body.height + 52
        Column {
            id: body
            x: 24
            y: 26
            width: parent.width - 48
            spacing: 14
            Column {
                visible: setup.recording === "closed"
                width: parent.width
                spacing: 14
                Item {
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: 92
                    height: 92
                    Rectangle {  // it is waiting to be called
                        id: ring
                        anchors.centerIn: parent
                        visible: step.trying
                        width: 92
                        height: 92
                        radius: 46
                        color: "transparent"
                        border { width: 2; color: Theme.mint }
                        Loop {
                            item: ring
                            ParallelAnimation {
                                NumberAnimation { target: ring; property: "scale"; from: 1; to: 1.30; duration: 1700; easing.type: Easing.OutCubic }
                                NumberAnimation { target: ring; property: "opacity"; from: 0.8; to: 0; duration: 1700; easing.type: Easing.OutCubic }
                            }
                            PauseAnimation { duration: 260 }
                        }
                    }
                    IconButton {
                        visible: !welcome.named
                        enabled: setup.hearing
                        size: 92
                        glyph: "\uE720"
                        glyphSize: 34
                        label: _("Record my phrase")
                        lit: true
                        onClicked: setup.record()
                    }
                    Rectangle {
                        anchors.fill: parent
                        visible: welcome.named
                        radius: 46
                        color: welcome.called ? Theme.mint : Theme.alpha(Theme.mint, 0.22)
                        Behavior on color { ColorAnimation { duration: Theme.normal } }
                        Icon {
                            anchors.centerIn: parent
                            text: welcome.called ? "\uE73E" : "\uE720"
                            size: 34
                            color: welcome.called ? (Theme.dark ? "#10231A" : "#FFFFFF") : Theme.mint
                        }
                        scale: welcome.called ? 1.06 : 1
                        Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
                    }
                }
                Words {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 16
                    font.weight: Font.DemiBold
                    Accessible.role: Accessible.StatusBar
                    Accessible.name: text
                    text: welcome.named ? "“" + setup.lastPhrase + "”"
                        : setup.hearing ? _("Record my phrase") : _("One moment, my attention is arriving")
                }
                PillButton {
                    visible: step.trying
                    anchors.horizontalCenter: parent.horizontalCenter
                    glyph: "\uE72C"
                    text: _("Record it again")
                    onClicked: setup.recordAgain()
                }
            }
            PhraseRecorder { width: parent.width }
        }
    }
    Fact {
        glyph: "\uE72E"
        title: _("Until you call, nothing is recorded")
        words: _("This computer only compares the sound with your phrase. Nothing is kept, and nothing leaves it.")
    }
}
