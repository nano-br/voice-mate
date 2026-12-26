import QtQuick

// What was downloaded, or will be: what it is for, its size and its licence.
Column {
    width: parent ? parent.width : 0

    Repeater {
        model: setup.modelRows
        Setting {
            id: pack
            required property string name
            required property string purpose
            required property string size
            required property string licence
            required property string link
            required property bool here
            title: name + "  ·  " + size
            about: purpose
            stacked: false
            first: false
            Row {
                spacing: 6
                IconButton {
                    size: 32
                    glyph: "\uE8A7"
                    glyphSize: 13
                    label: _("License: {license}").replace("{license}", pack.licence)
                    onClicked: setup.open(pack.link)
                }
                Icon {
                    width: 24
                    height: 32
                    text: pack.here ? "\uE73E" : "\uE896"
                    size: 15
                    color: pack.here ? Theme.mint : Theme.faint
                }
            }
        }
    }
}
