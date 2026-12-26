import QtQuick

// Something is wrong, and what can be done about it. In a narrow window the button goes under the words.
Glass {
    id: bar

    property real most: 600  // of its width
    readonly property real letters: most - words.x - 18
    readonly property bool stacked: remedy.visible && words.implicitWidth + 12 + remedy.width > letters

    visible: stage.trouble !== ""
    implicitWidth: words.x + (stacked ? Math.max(words.width, remedy.width) + 18 : remedy.visible ? words.width + remedy.width + 24 : words.width + 18)
    implicitHeight: stacked ? words.height + remedy.height + 40 : Math.max(52, words.height + 26)
    radius: 26
    color: Theme.glassStrong
    border.color: Theme.alpha(Theme.amber, 0.5)

    Icon {
        x: 18
        y: words.y + (Math.min(words.height, 20) - height) / 2
        text: "\uE7BA"
        size: 17
        color: Theme.amber
    }
    Text {
        id: words
        x: 47
        y: bar.stacked ? 14 : (bar.height - height) / 2
        width: Math.min(implicitWidth, bar.letters - (remedy.visible && !bar.stacked ? 12 + remedy.width : 0))
        text: stage.trouble
        textFormat: Text.PlainText
        color: Theme.ink
        wrapMode: Text.Wrap
        font.family: Theme.text
        font.pixelSize: 14
        Accessible.role: Accessible.AlertMessage
        Accessible.name: text
    }
    PillButton {
        id: remedy
        x: bar.stacked ? words.x : words.x + words.width + 12
        y: bar.stacked ? words.y + words.height + 12 : (bar.height - height) / 2
        visible: stage.remedyName !== ""
        main: true
        colour: Theme.honey
        text: stage.remedyName
        onClicked: stage.fix()
    }
}
