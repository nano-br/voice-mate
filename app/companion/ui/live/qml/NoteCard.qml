import QtQuick

// Something it understood. A correction strikes the old words through.
Glass {
    id: card

    required property int id
    required property string text
    required property string before

    implicitHeight: words.implicitHeight + 26
    radius: 16

    onTextChanged: if (before !== "") flash.restart()
    SequentialAnimation {
        id: flash
        ColorAnimation { target: card; property: "color"; to: Theme.alpha(Theme.tones[stage.tone][0], 0.45); duration: Theme.quick }
        ColorAnimation { target: card; property: "color"; to: Theme.glass; duration: Theme.slow * 2 }
    }

    Rectangle {
        id: mark
        x: 13
        anchors.verticalCenter: parent.verticalCenter
        width: 24; height: 24; radius: 12
        color: Theme.alpha(Theme.tones[stage.tone][0], 0.30)
        Icon { anchors.centerIn: parent; text: card.before === "" ? "\uE73E" : "\uE70F"; size: 11 }
    }
    Column {
        id: words
        anchors { left: mark.right; leftMargin: 12; right: parent.right; rightMargin: hover.hovered ? 40 : 14; verticalCenter: parent.verticalCenter }
        spacing: 2
        Text {
            width: parent.width
            text: card.text
            textFormat: Text.PlainText
            color: Theme.ink
            wrapMode: Text.Wrap
            font.family: Theme.text
            font.pixelSize: 15
            font.weight: Font.DemiBold
        }
        Text {
            visible: card.before !== ""
            width: parent.width
            text: card.before
            textFormat: Text.PlainText
            color: Theme.faint
            elide: Text.ElideRight
            font.family: Theme.text
            font.pixelSize: 13
            font.strikeout: true
        }
    }
    HoverHandler { id: hover }
    IconButton {
        anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
        size: 28
        glyph: "\uE711"
        label: _("Remove this note")
        opacity: hover.hovered || visualFocus ? 1 : 0
        onClicked: stage.removeNote(card.id)
    }
}
