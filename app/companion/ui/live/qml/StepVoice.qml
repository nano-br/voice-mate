import QtQuick

Step {
    title: _("How do I sound?")
    words: setup.speaking ? _("Try the voices and choose the one that you like to hear.")
                          : _("As soon as my voice arrives, you can choose it here.")

    Group { enabled: setup.speaking; opacity: enabled ? 1 : 0.5; VoiceSettings { } }
    Group { SpeakerSettings { } }
}
