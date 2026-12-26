import QtQuick

// The voice, how fast it is and how big whoever has it seems to be.
Column {
    id: voice

    width: parent ? parent.width : 0

    Item {
        width: parent.width
        height: picker.height + 28
        VoicePicker { id: picker; x: 14; y: 16; width: parent.width - 28 }
    }
    Setting {
        title: _("Pace")
        Slide {
            label: parent.parent.title
            low: _("Calm")
            high: _("Fast")
            from: 0.8
            to: 1.35
            chosen: setup.values.voice_speed
            onPicked: function(value) { setup.values.voice_speed = value }
        }
    }
    Setting {
        title: _("Size of the voice")
        Slide {
            label: parent.parent.title
            low: _("Big")
            high: _("Tiny")
            from: 0.85
            to: 1.35
            chosen: setup.values.voice_size
            onPicked: function(value) { setup.values.voice_size = value }
        }
    }
}
