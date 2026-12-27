import QtQuick

// Who the companion is.
Column {
    spacing: 18

    Group {
        title: _("Our names")
        NameSetting {
            title: _("What you call me")
            whose: "companion"
            hint: setup.name
            name: setup.values.name
            said: setup.values.name_said
            onNamed: function(text) { setup.values.name = text }
            onTaught: function(text) { setup.values.name_said = text }
        }
        NameSetting {
            title: _("What I call you")
            whose: "person"
            hint: _("Your name")
            name: setup.values.person
            said: setup.values.person_said
            onNamed: function(text) { setup.values.person = text }
            onTaught: function(text) { setup.values.person_said = text }
        }
    }
    Group {
        title: _("My voice")
        VoiceSettings { }
    }
    Group {
        title: _("How we meet")
        Setting {
            title: _("Where I appear")
            about: _("When you call me, or press the shortcut.")
            Choice {
                label: parent.parent.title
                options: setup.looks
                chosen: setup.values.look
                onPicked: function(value) { setup.values.look = value }
            }
        }
        Setting {
            title: _("The language we speak")
            Choice {
                label: parent.parent.title
                options: setup.languages
                chosen: setup.values.language
                onPicked: function(value) { setup.values.language = value }
            }
        }
    }
    Group {
        title: _("Claude Code")
        Setting {
            title: _("Claude Code by voice")
            about: _("I see your conversations, talk to them and take care of them for you.")
            Toggle {
                label: parent.parent.title
                checked: setup.values.claude_code === true
                onToggled: setup.values.claude_code = checked
            }
        }
    }
    Group {
        visible: setup.rules.length > 0
        title: _("What you asked me to keep")
        Repeater {
            model: setup.rules
            delegate: Setting {
                title: modelData
                PillButton {
                    text: _("Delete")
                    Accessible.name: _("Delete") + ": " + modelData
                    onClicked: setup.forgetRule(modelData)
                }
            }
        }
    }
    Group {
        title: _("What I remember")
        Setting {
            title: _("Remembering conversations")
            about: _("Kept only on this computer, so that the next conversation can go on from there.")
            Toggle {
                label: parent.parent.title
                checked: setup.values.memory === true
                onToggled: setup.values.memory = checked
            }
        }
        Repeater {
            model: setup.remembered
            delegate: Setting { title: modelData }
        }
        Setting {
            visible: setup.remembered.length > 0
            title: _("Forget all the conversations")
            PillButton {
                text: _("Delete")
                Accessible.name: _("Forget all the conversations")
                onClicked: setup.forgetTalks()
            }
        }
    }
    Group {
        title: _("Advanced")
        Setting {
            title: _("Personality")
            about: _("Who I am when we talk.")
            Choice {
                label: parent.parent.title
                options: setup.personalities
                chosen: setup.values.personality
                onPicked: function(value) { setup.values.personality = value }
            }
        }
        Setting {
            visible: setup.values.personality !== "none"
            title: _("Write it or choose the file")
            PillButton { text: _("Open"); onClicked: setup.editPersonality() }
        }
        Setting {
            title: _("My notes")
            about: setup.values.notes ? setup.values.notes
                : _("A folder of yours that I can look in. It works with Obsidian. What I read to answer goes to Claude through your account, as in any conversation with it.")
            PillButton { text: _("Choose"); Accessible.name: _("My notes"); onClicked: setup.chooseNotes() }
        }
        Setting {
            visible: !!setup.values.notes
            title: _("Stop using this folder")
            PillButton { text: _("Delete"); Accessible.name: _("Stop using this folder"); onClicked: setup.values.notes = "" }
        }
    }
    Group {
        title: _("Dictation")
        Setting {
            title: _("Write with your voice")
            about: setup.dictationShortcut === "" ? _("You speak, and your words are ready to paste in any window.")
                : _("In any window, press {shortcut}, speak, and press it again. Your words are ready to paste.").replace("{shortcut}", setup.dictationShortcut)
            PillButton { text: _("Last texts"); onClicked: setup.openDictation() }
        }
        Setting {
            title: _("While you dictate")
            about: _("At the bottom of the screen, without getting in the way.")
            Choice {
                label: parent.parent.title
                options: setup.dictationBars
                chosen: setup.values.dictation_bar
                onPicked: function(value) { setup.values.dictation_bar = value }
            }
        }
    }
    Group {
        title: _("The rest of VoiceMate")
        Setting {
            title: _("All the other settings")
            about: _("Shortcuts, sounds and the engine of the dictation.")
            PillButton { text: _("Open"); Accessible.name: parent.parent.title; onClicked: setup.openSettings() }
        }
        Setting {
            title: _("The first steps")
            about: _("I introduce myself once more.")
            PillButton { text: _("Do them again"); onClicked: welcome.begin() }
        }
    }
}
