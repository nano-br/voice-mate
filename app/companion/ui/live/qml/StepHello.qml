import QtQuick

Step {
    title: _("Nice to meet you!")
    words: _("I listen, talk, write and do things on this computer with you. First, our names.")
    onward: setup.complete || setup.downloading ? _("Go on") : _("Download and go on")

    Group {
        Setting {
            title: _("What do I call you?")
            Field {
                label: parent.parent.title
                hint: _("Your name")
                kept: setup.values.person
                onWritten: function(text) { setup.values.person = text }
            }
        }
        Setting {
            title: _("And what do you call me?")
            Field {
                label: parent.parent.title
                hint: setup.name
                kept: setup.values.name
                onWritten: function(text) { setup.values.name = text }
            }
        }
        Setting {
            title: _("Language")
            Choice {
                label: parent.parent.title
                options: setup.interfaceLanguages
                chosen: setup.values.interface
                onPicked: function(value) { setup.speak(value) }
            }
        }
    }
    Fact {
        glyph: "\uE72E"
        title: _("Your voice stays here")
        words: _("I hear and speak on this computer. Only the text of what you say goes to Claude, who thinks with me.")
    }
    Fact {
        visible: !setup.complete
        glyph: "\uE896"
        title: _("{size} to download, only once").replace("{size}", setup.needed)
        words: _("They are the models of my voice and my hearing. They work without a graphics card, and we go on talking while they arrive.")
    }
}
