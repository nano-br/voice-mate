import QtQuick

// What runs on this computer.
Column {
    spacing: 18

    Words {
        width: parent.width - 12
        x: 6
        color: Theme.soft
        text: _("I hear and speak with these models, on this computer and without a graphics card. Your voice never leaves it: only the text of what you say goes to Claude.")
    }
    Group {
        Setting {
            title: _("How I understand you")
            about: hearing.note
            Choice {
                id: hearing
                label: parent.parent.title
                options: setup.recognizers
                chosen: setup.values.speech
                onPicked: function(value) { setup.values.speech = value }
            }
        }
        ModelList { }
        Item {
            width: parent.width
            height: 68
            visible: setup.downloading || setup.downloadFailed || !setup.complete
            DownloadBar { x: 18; y: 12; width: parent.width - 36 }
            PillButton {
                x: 18
                y: 15
                visible: !setup.downloading && !setup.downloadFailed && !setup.complete
                main: true
                glyph: "\uE896"
                text: _("Download {size}").replace("{size}", setup.needed)
                onClicked: setup.install()
            }
        }
    }
}
