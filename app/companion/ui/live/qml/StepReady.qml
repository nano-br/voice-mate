import QtQuick

Step {
    id: step

    property Item fox
    // Whoever used VoiceMate before was given neither of them without being asked.
    property bool offersShortcut: false
    property bool offersStrip: false

    Component.onCompleted: {
        offersShortcut = setup.shortcut === ""
        offersStrip = setup.values.dictation_bar === "off"
    }

    title: _("All set!")
    words: !setup.complete ? _("My hearing is still arriving. I tell you as soon as we can talk.")
        : welcome.named && setup.shortcut === "" ? _("Say “{phrase}”, or click my icon near the clock.").replace("{phrase}", setup.lastPhrase)
        : welcome.named ? _("Say “{phrase}”, press {shortcut} over any window, or click my icon near the clock.").replace("{phrase}", setup.lastPhrase).replace("{shortcut}", setup.shortcut)
        : setup.shortcut === "" ? _("Click my icon near the clock, and I come.")
        : _("Press {shortcut} over any window, or click my icon near the clock, and I come.").replace("{shortcut}", setup.shortcut)
    onward: setup.complete ? _("Start talking") : _("Done")

    Words { text: _("Where do you want to see me?"); font.weight: Font.DemiBold; leftPadding: 4; bottomPadding: -6 }
    Row {
        width: parent.width
        spacing: 14
        LookCard {
            id: roomy
            width: (parent.width - 14) / 2
            height: Math.max(implicitHeight, tiny.implicitHeight)
            fox: step.fox
            look: setup.looks[0]
        }
        LookCard {
            id: tiny
            width: roomy.width
            height: roomy.height
            fox: step.fox
            look: setup.looks[1]
        }
    }
    Fact {
        visible: setup.dictationShortcut !== ""
        glyph: "\ue70f"
        title: _("And I write for you, in any window")
        words: _("Press {shortcut}, speak, and press it again. Your words are ready to paste.").replace("{shortcut}", setup.dictationShortcut)
    }
    Group {
        Setting {
            visible: step.offersShortcut
            title: _("Shortcut to talk")
            about: setup.chordProblem !== "" ? setup.chordProblem + ". " + setup.chordRule : _("Works over any window.")
            aboutColour: setup.chordProblem !== "" ? Theme.amber : Theme.soft
            HotkeyField { }
        }
        Setting {
            visible: step.offersStrip
            title: _("While you dictate")
            about: _("At the bottom of the screen, without getting in the way.")
            Choice {
                label: parent.parent.title
                options: setup.dictationBars
                chosen: setup.values.dictation_bar
                onPicked: function(value) { setup.values.dictation_bar = value }
            }
        }
        Setting {
            title: _("Start together with Windows")
            about: _("Then I am always one call away. You can change this whenever you want.")
            stacked: false
            Toggle { label: parent.parent.title; checked: setup.values.at_login; onToggled: setup.values.at_login = checked }
        }
    }
}
