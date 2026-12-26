import QtQuick
import QtQuick.Templates as T

// The voices, from one end of the list to the other. Choosing one makes it speak.
Column {
    id: picker

    readonly property int across: width / setup.voices.length < 40 ? Math.ceil(setup.voices.length / 2) : setup.voices.length
    readonly property real place: Math.min(50, width / across)
    readonly property string name: (setup.voices.find(voice => voice.value === setup.voice) || { name: "" }).name

    width: 460
    spacing: 4

    Grid {
        id: row
        anchors.horizontalCenter: parent.horizontalCenter
        columns: picker.across
        Repeater {
            model: setup.voices
            T.AbstractButton {
                id: voice
                required property var modelData
                readonly property bool chosen: setup.voice === modelData.value
                readonly property color tone: Qt.tint(Theme.coral, Theme.alpha(Theme.tones.thinking[1], modelData.depth * 0.95))

                width: picker.place
                height: picker.place + 4
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.role: Accessible.RadioButton
                Accessible.checkable: true
                Accessible.checked: chosen
                Accessible.name: modelData.name
                onClicked: {
                    if (chosen) setup.tryVoice()
                    else setup.values.voice = modelData.value
                }

                background: Item {
                    Rectangle {  // it is speaking
                        anchors.centerIn: parent
                        visible: voice.chosen
                        width: disc.width + 6 + pulse.own * 12
                        height: width
                        radius: width / 2
                        color: Theme.alpha(voice.tone, 0.35)
                    }
                    Rectangle {
                        id: disc
                        anchors.centerIn: parent
                        width: picker.place - 10
                        height: width
                        radius: width / 2
                        scale: voice.pressed ? 0.92 : voice.hovered ? 1.06 : 1
                        color: voice.chosen ? voice.tone : Theme.alpha(voice.tone, voice.hovered ? 0.34 : 0.20)
                        border.width: voice.visualFocus ? 2 : 1
                        border.color: voice.visualFocus ? Theme.ink : Theme.alpha(voice.tone, 0.55)
                        Behavior on scale { NumberAnimation { duration: Theme.quick } }
                        Behavior on color { ColorAnimation { duration: Theme.quick } }
                    }
                }
                contentItem: Item {
                    Row {  // the last ones move more slowly
                        anchors.centerIn: parent
                        spacing: 1.5 + voice.modelData.depth * 1.5
                        Repeater {
                            model: 7 - Math.round(voice.modelData.depth * 3)
                            Rectangle {
                                required property int index
                                readonly property real wave: Math.abs(Math.sin(index * (2.1 - voice.modelData.depth * 0.7) + 0.9))
                                anchors.verticalCenter: parent.verticalCenter
                                width: 2 + voice.modelData.depth
                                height: 4 + wave * 13
                                radius: width / 2
                                color: voice.chosen ? "#FFFFFF" : Theme.ink
                                opacity: voice.chosen ? 1 : 0.7
                            }
                        }
                    }
                }
            }
        }
    }
    component Small: Text { textFormat: Text.PlainText; color: Theme.faint; font.family: Theme.small; font.pixelSize: 12; Accessible.ignored: true }
    Item {
        width: Math.max(row.width, first.width + last.width + 28)  // there may be only a few of them
        height: 16
        anchors.horizontalCenter: parent.horizontalCenter
        Small { id: first; x: 6; text: setup.voiceEnds[0] }
        Small { id: last; anchors { right: parent.right; rightMargin: 6 } text: setup.voiceEnds[1] }
    }
    Small {
        width: parent.width
        topPadding: 8
        horizontalAlignment: Text.AlignHCenter
        color: Theme.ink
        font.pixelSize: 14
        font.weight: Font.DemiBold
        text: picker.name
    }
}
