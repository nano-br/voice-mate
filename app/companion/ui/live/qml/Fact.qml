import QtQuick

// Something worth knowing before going on.
Item {
    property alias glyph: icon.text
    property alias title: title.text
    property alias words: words.text

    width: parent ? parent.width : 0
    height: visible ? column.height : 0

    Rectangle {
        id: disc
        x: 4
        width: 38
        height: 38
        radius: 19
        color: Theme.alpha(Theme.coral, 0.16)
        Icon { id: icon; anchors.centerIn: parent; size: 16; color: Theme.coral }
    }
    Column {
        id: column
        x: 58
        width: parent.width - 62
        spacing: 2
        Words { id: title; width: parent.width; font.weight: Font.DemiBold }
        Words { id: words; width: parent.width; color: Theme.soft; font.pixelSize: 13 }
    }
}
