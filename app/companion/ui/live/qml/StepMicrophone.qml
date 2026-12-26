import QtQuick

Step {
    title: _("Can I hear you?")
    words: _("Say anything. The sound is only used to draw these waves.")
    onward: _("Go on")
    eager: setup.heardYou

    Group { MicrophoneSettings { } }
    Fact {
        glyph: "\uE7F6"
        title: _("You don't need headphones")
        words: _("I take away what the computer plays: music, videos and my own voice.")
    }
    Fact {
        glyph: "\uE769"
        title: _("Interrupt me whenever you want")
        words: _("Just speak: I stop, listen and change what I was going to say.")
    }
}
