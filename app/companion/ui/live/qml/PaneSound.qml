import QtQuick

// The microphone and the loudspeaker.
Column {
    spacing: 18

    Group { title: _("What I hear"); MicrophoneSettings { } }
    Group { title: _("What you hear"); SpeakerSettings { } }
    Group {
        title: _("While I speak")
        Setting {
            title: _("You can interrupt me")
            about: _("Just speak: I stop and listen.")
            stacked: false
            Toggle { label: parent.parent.title; checked: setup.values.interruptions; onToggled: setup.values.interruptions = checked }
        }
        Setting {
            title: _("Ignore what the computer plays")
            about: _("Music, videos and my own voice are not taken for you, even without headphones.")
            stacked: false
            Toggle { label: parent.parent.title; checked: setup.values.remove_echo; onToggled: setup.values.remove_echo = checked }
        }
    }
}
