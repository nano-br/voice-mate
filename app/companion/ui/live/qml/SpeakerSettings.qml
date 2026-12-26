import QtQuick

// Where the voice comes out, how loud, and whether the microphone hears it.
Column {
    width: parent ? parent.width : 0

    Setting {
        title: _("Loudspeaker")
        about: choice.note
        Choice {
            id: choice
            label: parent.parent.title
            options: setup.loudspeakers
            chosen: setup.values.output_device
            onPicked: function(value) { setup.values.output_device = value }
        }
    }
    Setting {
        title: _("Volume")
        Slide {
            label: parent.parent.title
            from: 0
            to: 1
            chosen: setup.values.volume
            onPicked: function(value) { setup.values.volume = value }
        }
    }
    Setting {
        title: _("How it sounds from here")
        about: setup.echo !== "" ? setup.echo : _("I say a sentence and check whether the microphone hears it.")
        aboutColour: setup.echoLeft ? Theme.amber : Theme.soft
        stacked: false
        PillButton { glyph: "\uE768"; text: _("Try it"); enabled: setup.speaking; onClicked: setup.tryVoice() }
    }
}
