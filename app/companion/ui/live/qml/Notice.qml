import QtQuick

// It has just changed one of its settings: which, and a way back.
Glass {
    id: notice

    property real most: 420  // of its width

    visible: stage.adjusted !== ""
    implicitWidth: words.width + 36 + (undo.visible ? undo.width + 6 : 0)
    implicitHeight: Math.max(40, words.height + 18)
    radius: 20
    color: Theme.glassStrong

    Text {
        id: words
        x: 18
        anchors.verticalCenter: parent.verticalCenter
        width: Math.min(implicitWidth, notice.most - 36 - (undo.visible ? undo.width + 6 : 0))
        text: stage.adjusted
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        color: Theme.ink
        font.family: Theme.text
        font.pixelSize: 13
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    PillButton {
        id: undo
        anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
        visible: stage.undoable
        implicitHeight: 32
        text: _("Undo")
        onClicked: stage.undoChange()
    }
}
