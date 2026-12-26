import QtQuick

// Something it is doing on the side, or did. What needs permission says exactly what it is.
Glass {
    id: card

    required property int id
    required property string request
    required property string progress
    required property string step
    required property string detail
    required property string asks
    required property string exactly
    required property string result
    property bool whole: false
    property real tallest: 4000  // of the card, where there is no way to scroll to its buttons
    readonly property bool first: card.id === stage.askingTask  // of the ones that ask
    readonly property bool working: progress === "working"
    readonly property color mark: asks !== "" ? Theme.amber : progress === "done" ? Theme.mint : progress === "failed" ? Theme.coral : Theme.soft

    implicitHeight: body.implicitHeight + 28
    radius: 16
    border.color: asks !== "" ? Theme.alpha(Theme.amber, 0.65) : Theme.line

    Column {
        id: body
        x: 14
        y: 14
        width: parent.width - 28
        spacing: 8

        Item {
            id: heading
            width: parent.width
            height: Math.max(title.implicitHeight, 24)
            Icon {
                id: glyph
                width: 24; height: 24
                visible: !card.working || card.asks !== ""
                text: card.asks !== "" ? "\uE72E" : card.progress === "done" ? "\uE73E" : card.progress === "failed" ? "\uE7BA" : "\uE711"
                size: 14
                color: card.mark
            }
            Dots { anchors.centerIn: glyph; visible: card.working && card.asks === "" }
            Text {
                id: title
                anchors { left: glyph.right; leftMargin: 10; right: stop.left; rightMargin: 6; verticalCenter: glyph.verticalCenter }
                anchors.verticalCenterOffset: (implicitHeight - Math.min(implicitHeight, 24)) / 2
                text: card.request
                textFormat: Text.PlainText
                color: Theme.ink
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.family: Theme.text
                font.pixelSize: 14
                font.weight: Font.DemiBold
            }
            IconButton {
                id: stop
                anchors.right: parent.right
                anchors.rightMargin: -4
                size: 28
                visible: card.working
                glyph: "\uE711"
                label: _("Stop this task")
                onClicked: stage.cancelTask(card.id)
            }
        }
        Text {
            visible: card.working && card.asks === ""
            width: parent.width
            leftPadding: 34
            text: card.detail === "" ? card.step : card.step + "  ·  " + card.detail
            textFormat: Text.PlainText
            color: Theme.soft
            elide: Text.ElideMiddle
            font.family: Theme.small
            font.pixelSize: 12
        }
        Column {
            id: question
            readonly property real rest: heading.height + what.height + answers.height + (aloud.visible ? aloud.height + 10 : 0) + 72
            visible: card.asks !== ""
            enabled: visible  // an answer that is gone does not keep the keyboard for the next question
            width: parent.width
            spacing: 10
            Text {
                id: what
                width: parent.width
                text: card.asks
                textFormat: Text.PlainText
                color: Theme.ink
                wrapMode: Text.Wrap
                font.family: Theme.text
                font.pixelSize: 14
            }
            Rectangle {  // all of it can be read: nobody allows what they did not see
                visible: card.exactly !== ""
                width: parent.width
                height: Math.min(command.implicitHeight, Math.max(48, Math.min(160, card.tallest - question.rest))) + 16
                radius: 10
                color: Theme.dark ? "#66000000" : "#12221530"
                border.width: view.activeFocus ? 2 : 0
                border.color: Theme.ink
                Flickable {
                    id: view
                    function roll(by) { contentY = Math.max(0, Math.min(contentHeight - height, contentY + by)) }
                    anchors { fill: parent; leftMargin: 10; rightMargin: 4; topMargin: 8; bottomMargin: 8 }
                    clip: true
                    contentWidth: width
                    contentHeight: command.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    activeFocusOnTab: contentHeight > height
                    Keys.onUpPressed: roll(-32)
                    Keys.onDownPressed: roll(32)
                    Text {
                        id: command
                        width: view.width - 12
                        text: card.exactly
                        textFormat: Text.PlainText
                        color: Theme.soft
                        wrapMode: Text.WrapAnywhere
                        font.family: "Cascadia Mono"
                        font.pixelSize: 12
                        onTextChanged: view.contentY = 0
                    }
                }
                Scroll { target: view; inset: 0; color: Theme.soft }
            }
            Row {
                id: answers
                spacing: 8
                PillButton { text: _("Allow"); main: true; colour: Theme.honey; onClicked: stage.decide(card.id, true) }
                PillButton { text: _("Don't allow"); onClicked: stage.decide(card.id, false) }
            }
            Text {
                id: aloud
                width: parent.width
                visible: stage.talking
                text: _("Or just answer out loud.")
                textFormat: Text.PlainText
                color: Theme.soft
                wrapMode: Text.Wrap
                font.family: Theme.small
                font.pixelSize: 12
            }
        }
        Text {
            id: outcome
            visible: card.result !== ""
            width: parent.width
            text: card.result
            textFormat: Text.PlainText
            color: Theme.soft
            wrapMode: Text.Wrap
            maximumLineCount: card.whole ? 400 : 5
            elide: Text.ElideRight
            font.family: Theme.text
            font.pixelSize: 13
            lineHeight: 1.12
        }
        Row {
            visible: outcome.visible
            spacing: 4
            leftPadding: -6
            IconButton { size: 30; glyph: "\uE8C8"; label: _("Copy"); onClicked: stage.copy(card.result) }
            IconButton {
                size: 30
                visible: outcome.truncated || card.whole
                glyph: card.whole ? "\uE70E" : "\uE70D"
                label: card.whole ? _("Show less") : _("Show everything")
                onClicked: card.whole = !card.whole
            }
        }
    }
}
