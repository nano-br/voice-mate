import QtQuick

// Whether Claude Code is here and signed in, and the button that solves it.
Column {
    id: card

    readonly property bool asks: setup.claude === "missing" || setup.claude === "signed_out"

    width: parent ? parent.width : 0
    spacing: 0

    Setting {
        title: "Claude"
        about: setup.claudeWords
        aboutColour: card.asks ? Theme.amber : Theme.soft
        stacked: false
        Row {
            Dots { visible: setup.claude === "" }
            Icon { visible: setup.claude === "ready"; text: "\uE73E"; size: 20; color: Theme.mint }
            PillButton {
                visible: card.asks
                enabled: !opening.running
                main: true
                text: setup.claude === "missing" ? _("Install") : _("Sign in")
                onClicked: { opening.restart(); setup.solveClaude() }
                Timer { id: opening; interval: 4000 }  // its window takes a moment to appear
            }
        }
    }
    Column {
        visible: card.asks
        x: 18
        width: parent.width - 36
        bottomPadding: 16
        spacing: 10
        Words {
            width: parent.width
            color: Theme.soft
            font.pixelSize: 13
            text: setup.claude === "missing"
                ? _("The button opens a window with the official installer and then your browser, to sign in. It runs this command, which you can also run yourself:")
                : _("The button opens a window and then your browser. It runs this command, which you can also run yourself:")
        }
        Rectangle {
            width: parent.width
            height: command.implicitHeight + 22
            radius: 10
            color: Theme.dark ? "#40000000" : "#0D221530"
            Text {
                id: command
                x: 14
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - 58
                wrapMode: Text.Wrap
                text: setup.claudeCommand
                textFormat: Text.PlainText
                color: Theme.ink
                font.family: "Consolas"
                font.pixelSize: 13
            }
            IconButton {
                anchors { right: parent.right; rightMargin: 3; verticalCenter: parent.verticalCenter }
                size: 32
                glyph: "\uE8C8"
                label: _("Copy the command")
                onClicked: stage.copy(setup.claudeCommand)
            }
        }
        Words {
            width: parent.width
            color: Theme.faint
            font.family: Theme.small
            font.pixelSize: 12
            text: _("You need a Pro, Max, Team or Enterprise plan, or a Claude Console account.")
        }
    }
}
