import QtQuick

// How the conversation goes and who thinks in it.
Column {
    spacing: 18

    Group {
        title: _("Who thinks")
        ClaudeCard { }
        Setting {
            title: _("Who talks to you")
            about: _("It has to be quick: every answer begins here.")
            Choice {
                label: parent.parent.title
                options: setup.claudeModels
                chosen: setup.values.model
                onPicked: function(value) { setup.values.model = value }
            }
        }
        Setting {
            title: _("Who does what you ask")
            about: _("Works on the tasks while we go on talking.")
            Choice {
                label: parent.parent.title
                options: setup.claudeModels
                chosen: setup.values.task_model
                onPicked: function(value) { setup.values.task_model = value }
            }
        }
        Setting {
            title: _("What it may do alone")
            about: permission.note
            Choice {
                id: permission
                label: parent.parent.title
                options: setup.permissions
                chosen: setup.values.permission
                onPicked: function(value) { setup.values.permission = value }
            }
        }
    }
    Group {
        title: _("Our conversation")
        Setting {
            title: _("How long I wait for you")
            about: setup.patiences[patience.current].note
            Segments {
                id: patience
                label: parent.parent.title
                names: setup.patiences.map(function(option) { return option.name })
                current: Math.max(0, setup.patiences.findIndex(function(option) { return option.value === setup.values.patience }))
                onPicked: function(index) { setup.values.patience = setup.patiences[index].value }
            }
        }
        Setting {
            title: _("Shortcut to talk")
            about: setup.chordProblem !== "" ? setup.chordProblem + ". " + setup.chordRule : _("Works over any window.")
            aboutColour: setup.chordProblem !== "" ? Theme.amber : Theme.soft
            HotkeyField { }
        }
    }
}
