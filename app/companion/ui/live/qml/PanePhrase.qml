import QtQuick

// Calling the companion with a phrase of the person.
Column {
    id: pane
    readonly property bool any: setup.phraseRows.count > 0
    spacing: 18

    Group {
        Setting {
            title: _("I come when you call")
            about: _("The microphone stays open, waiting for your phrase. Nothing is recorded, and nothing leaves this computer until you say it.")
            stacked: false
            Toggle {
                label: parent.parent.title
                enabled: pane.any
                checked: pane.any && setup.values.wait_for_phrase
                onToggled: setup.values.wait_for_phrase = checked
            }
        }
        Setting {
            visible: pane.any
            title: _("How sure I have to be")
            about: _("Closer to easy, I come more often, also when it was not for me.")
            Slide {
                label: parent.parent.title
                low: _("Strict")
                high: _("Easy")
                from: 0
                to: 1
                chosen: setup.values.wake_sensitivity
                onPicked: function(value) { setup.values.wake_sensitivity = value }
            }
        }
    }
    Group {
        title: _("Your phrases")
        Repeater {
            model: setup.phraseRows
            Setting {
                id: phrase
                required property var model
                stacked: false
                Row {
                    spacing: 6
                    Field {
                        width: pane.width - 82
                        label: _("Name of the phrase")
                        kept: phrase.model.name
                        onWritten: function(text) { if (text.trim() !== "") setup.renamePhrase(phrase.model.id, text) }
                    }
                    IconButton {
                        size: 40
                        glyph: "\uE74D"
                        glyphSize: 15
                        label: _("Forget this phrase")
                        onClicked: setup.removePhrase(phrase.model.id)
                    }
                }
            }
        }
        Item {
            width: parent.width
            height: (setup.recording === "closed" ? start.height : recorder.height) + 36
            Column {
                id: start
                x: 18
                y: 18
                width: parent.width - 36
                spacing: 14
                visible: setup.recording === "closed"
                Words {
                    width: parent.width
                    color: Theme.soft
                    font.pixelSize: 13
                    text: _("Choose two or more words that you don't say all the time, like “{example}”. I compare the sound: it can be in any language, and it is your voice that calls me.").replace("{example}", _("Hey {name}").replace("{name}", setup.name))
                }
                PillButton {
                    main: true
                    glyph: "\uE720"
                    text: pane.any ? _("Record another phrase") : _("Record my phrase")
                    enabled: setup.hearing
                    onClicked: setup.record()
                }
            }
            PhraseRecorder { id: recorder; x: 18; y: 18; width: parent.width - 36 }
        }
    }
}
