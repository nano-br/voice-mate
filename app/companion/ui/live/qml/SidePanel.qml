import QtQuick

// Beside the fox: what it understood, what it is doing and the conversation in writing.
Item {
    id: panel

    property alias page: tabs.current
    readonly property bool blank: stage.noteRows.count === 0 && stage.taskRows.count === 0

    // where a card is, for whoever stands beside: the middle of its text, inside of what shows
    function placeOf(tasks, row) {
        const card = tabs.current === 0 ? (tasks ? doing : understood).itemAtIndex(row) : null
        const at = card ? card.mapToItem(now, 0, card.height / 2).y : now.height / 4
        return Qt.point(parent.width - width * 0.6, y + now.y + Math.max(0, Math.min(now.height, at)))
    }

    MouseArea { anchors.fill: parent }  // in a narrow window, what is behind it closes it

    Item {
        id: top
        width: parent.width
        height: 40
        Segments {
            id: tabs
            anchors.verticalCenter: parent.verticalCenter
            names: [_("Now"), _("Conversation")]
            onPicked: function(index) { current = index }
        }
        IconButton {
            anchors { right: parent.right; verticalCenter: parent.verticalCenter }
            size: 34
            visible: tabs.current === 0 && stage.noteRows.count > 0
            glyph: "\uE8C8"
            label: _("Copy the notes")
            onClicked: stage.copyNotes()
        }
    }

    component Title: Text {
        textFormat: Text.PlainText
        color: Theme.soft
        font.family: Theme.small
        font.pixelSize: 12
        font.weight: Font.DemiBold
        leftPadding: 4
    }
    component Cards: ListView {
        width: parent.width
        height: contentHeight
        interactive: false
        spacing: 8
        add: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.normal }
            NumberAnimation { property: "x"; from: 36; to: 0; duration: Theme.normal * 1.5; easing.type: Easing.OutCubic }
        }
        remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: Theme.quick } }
        displaced: Transition { NumberAnimation { properties: "y"; duration: Theme.normal; easing.type: Easing.OutCubic } }
    }

    Flickable {
        id: now
        anchors { top: top.bottom; topMargin: 12; left: parent.left; right: parent.right; bottom: parent.bottom }
        visible: tabs.current === 0
        clip: true
        contentHeight: column.implicitHeight + 12
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: column
            width: parent.width
            spacing: 10
            Title { text: _("What I understood"); visible: stage.noteRows.count > 0 }
            Cards {
                id: understood
                visible: stage.noteRows.count > 0
                model: stage.noteRows
                delegate: NoteCard { width: ListView.view.width }
            }
            Item { width: 1; height: 4; visible: stage.noteRows.count > 0 && stage.taskRows.count > 0 }
            Title { text: _("What I'm doing"); visible: stage.taskRows.count > 0 }
            Cards {
                id: doing
                visible: stage.taskRows.count > 0
                model: stage.taskRows
                delegate: TaskCard { width: ListView.view.width }
            }
            Text {
                visible: panel.blank
                width: parent.width
                topPadding: 8
                leftPadding: 4
                text: _("While you talk, I write here what I understood and what I am doing for you.")
                textFormat: Text.PlainText
                color: Theme.soft
                wrapMode: Text.Wrap
                lineHeight: 1.15
                font.family: Theme.text
                font.pixelSize: 14
            }
        }
    }

    Scroll { target: now; inset: -9; visible: now.visible && share < 0.999 }

    ListView {
        id: talk
        property bool follows: true
        anchors.fill: now
        visible: tabs.current === 1
        clip: true
        spacing: 8
        model: stage.lineRows
        boundsBehavior: Flickable.StopAtBounds
        delegate: LineBubble { width: ListView.view.width }
        onMovementEnded: follows = atYEnd
        onContentHeightChanged: if (follows) Qt.callLater(positionViewAtEnd)
        onVisibleChanged: if (visible) { follows = true; Qt.callLater(positionViewAtEnd) }
        Text {
            visible: talk.count === 0
            width: parent.width
            topPadding: 8
            leftPadding: 4
            text: _("Nothing was said yet.")
            textFormat: Text.PlainText
            color: Theme.soft
            font.family: Theme.text
            font.pixelSize: 14
        }
    }
}
