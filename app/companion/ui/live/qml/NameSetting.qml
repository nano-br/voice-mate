import QtQuick

// A name, and how it sounds: the voice may read it as a word of the language it speaks.
Setting {
    id: setting

    required property string whose  // "companion" or "person"
    property string hint
    property string name
    property string said
    property bool heard: false  // the person listened to it once
    property string saidBefore  // the sound of the name there was when they came to it
    signal named(string text)
    signal taught(string text)

    function listen() {
        heard = true
        setup.sayName(whose)
    }

    Column {
        id: column
        readonly property real across: parent && parent.stretch ? parent.stretch : 278
        width: across
        spacing: 10

        Row {
            readonly property real stretch: column.across - ear.width - spacing
            spacing: 8
            IconButton {
                id: ear
                size: 40
                plain: false
                glyph: "\uE767"
                label: _("Hear how I say it")
                enabled: setup.speaking && (setting.name !== "" || setting.whose === "companion")
                onClicked: setting.listen()
            }
            Field {
                label: setting.title
                hint: setting.hint
                kept: setting.name
                onActiveFocusChanged: if (activeFocus) setting.saidBefore = setting.said
                onWritten: function(text) {
                    setting.named(text)
                    const sound = text === before ? setting.saidBefore : ""  // another name sounds in another way
                    if (setting.said !== sound) setting.taught(sound)
                }
            }
        }
        Words {
            width: column.across
            visible: way.visible
            text: _("If I say it wrong, write it the way it sounds:")
            color: Theme.soft
            font.pixelSize: 13
        }
        Field {
            id: way
            width: column.across
            visible: setting.heard || setting.said !== "" || activeFocus  // also when they erase it to write it again
            label: _("How it sounds")
            hint: setting.name || setting.hint
            kept: setting.said
            onWritten: function(text) { setting.taught(text) }
            onAccepted: setting.listen()
        }
    }
}
