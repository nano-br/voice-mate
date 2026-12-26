import QtQuick

// The download of the models: how far it is, or what made it stop.
Item {
    id: download

    visible: setup.downloading || setup.downloadFailed
    implicitHeight: 44

    Icon {
        id: icon
        anchors.verticalCenter: parent.verticalCenter
        text: setup.downloading ? "\uE896" : "\uE7BA"
        size: 17
        color: setup.downloading ? Theme.coral : Theme.amber
    }
    Column {
        anchors { left: icon.right; leftMargin: 12; right: button.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
        spacing: 7
        Words {
            id: said
            width: parent.width
            text: setup.downloading && whole.advanceWidth < width ? whole.text : setup.downloadWords
            maximumLineCount: setup.downloading ? 1 : 2
            elide: Text.ElideRight
            font.pixelSize: 13
            color: Theme.soft
            Accessible.role: Accessible.StatusBar
            Accessible.name: setup.downloading ? _("Downloading my voice and my hearing") : text
            TextMetrics {
                id: whole
                font: said.font
                text: _("Downloading my voice and my hearing") + "  ·  " + setup.downloadWords
            }
        }
        Bar { visible: setup.downloading; width: parent.width; share: setup.share }
    }
    IconButton {
        id: button
        anchors { right: parent.right; verticalCenter: parent.verticalCenter }
        size: 34
        glyph: setup.downloading ? "\uE769" : "\uE72C"
        glyphSize: 13
        label: setup.downloading ? _("Pause: what has arrived is kept") : _("Try again")
        onClicked: setup.downloading ? setup.pause() : setup.install()
    }
}
