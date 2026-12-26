import QtQuick
import QtQuick.Templates as T

// For when talking is not possible. The answer still comes with its voice.
Glass {
    id: bar

    signal closed()
    function begin(text) { field.text = text; field.forceActiveFocus(); field.cursorPosition = text.length }

    implicitHeight: 50
    radius: 25
    color: Theme.glassStrong

    T.TextField {
        id: field
        anchors { left: parent.left; leftMargin: 20; right: send.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
        height: 40
        verticalAlignment: TextInput.AlignVCenter
        color: Theme.ink
        selectionColor: Theme.alpha(Theme.coral, 0.45)
        selectedTextColor: Theme.ink
        placeholderText: _("Write to {name}").replace("{name}", stage.name)
        placeholderTextColor: Theme.faint
        font.family: Theme.text
        font.pixelSize: 15
        Accessible.name: placeholderText
        Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: field.text === "" && field.preeditText === ""
            text: field.placeholderText
            textFormat: Text.PlainText
            color: Theme.faint
            font: field.font
            Accessible.ignored: true
        }
        onAccepted: if (text.trim() !== "") { stage.write(text); text = "" }
        Keys.onShortcutOverride: function(event) { event.accepted = event.key === Qt.Key_Escape }  // not for the window
        Keys.onEscapePressed: bar.closed()
    }
    IconButton {
        id: send
        anchors { right: parent.right; rightMargin: 6; verticalCenter: parent.verticalCenter }
        size: 38
        glyph: "\uE724"
        label: _("Send")
        enabled: field.text.trim() !== ""
        lit: enabled
        onClicked: field.accepted()
    }
}
