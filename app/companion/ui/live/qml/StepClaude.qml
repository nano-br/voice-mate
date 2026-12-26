import QtQuick

Step {
    title: _("I think with Claude")
    words: _("Claude Code is the program that gives me ideas and hands. It works with the account that you already have there.")
    onward: setup.claude === "missing" || setup.claude === "signed_out" ? _("Do it later") : _("Go on")
    eager: setup.claude === "ready" || setup.claude === "unknown"

    Group { ClaudeCard { } }
    PillButton {
        visible: setup.claude === "missing"
        glyph: "\uE8A7"
        text: _("About the plans")
        onClicked: setup.open("https://claude.com/pricing")
    }
    Fact {
        glyph: "\uE73E"
        title: _("I do things, not only talk")
        words: _("Ask me to look something up, write a file or fix a program. I work on it while we go on talking.")
    }
    Fact {
        glyph: "\uE8D7"
        title: _("I ask before I change anything")
        words: _("I ask aloud, and you answer aloud. You decide in the settings what I may do alone.")
    }
}
