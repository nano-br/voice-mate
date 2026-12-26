import QtQuick
import QtQuick.Templates as T

// A line to write in. `written` comes when the person is done with it.
T.TextField {
    id: field

    property string label
    property string hint
    property string kept  // what is written there from the outside
    property string before  // what there was when the person came to it
    signal written(string text)

    implicitWidth: 230
    width: parent && parent.stretch ? parent.stretch : implicitWidth
    implicitHeight: 40
    leftPadding: 14
    rightPadding: 14
    verticalAlignment: TextInput.AlignVCenter
    maximumLength: 60
    color: Theme.ink
    selectionColor: Theme.alpha(Theme.coral, 0.45)
    selectedTextColor: Theme.ink
    font.family: Theme.text
    font.pixelSize: 14
    selectByMouse: true
    Accessible.name: label

    onKeptChanged: if (!activeFocus) text = kept
    Component.onCompleted: text = kept
    onActiveFocusChanged: if (activeFocus) before = text
    onTextEdited: written(text)
    Keys.onShortcutOverride: function(event) { event.accepted = event.key === Qt.Key_Escape }  // it is not for the page
    Keys.onEscapePressed: {
        if (text !== before) { text = before; written(text) }
        focus = false
    }
    onAccepted: focus = false

    background: Rectangle {
        radius: 12
        color: field.activeFocus ? Theme.glassStrong : Theme.glass
        border.width: field.activeFocus ? 2 : 1
        border.color: field.activeFocus ? Theme.coral : Theme.line
    }
    Text {
        x: field.leftPadding
        anchors.verticalCenter: parent.verticalCenter
        width: field.availableWidth
        visible: field.text === "" && field.preeditText === ""
        text: field.hint
        textFormat: Text.PlainText
        color: Theme.faint
        font: field.font
        elide: Text.ElideRight
        Accessible.ignored: true
    }
}
