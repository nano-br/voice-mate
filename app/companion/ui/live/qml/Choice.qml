import QtQuick
import QtQuick.Templates as T

// One of a list: `options` are {value, name, note}.
T.ComboBox {
    id: choice

    property string label
    property var options: []
    property var chosen
    signal picked(var value)

    readonly property string note: currentIndex >= 0 && options[currentIndex] ? options[currentIndex].note : ""
    // What a screen reader says: the arrows go through the open list while the focus stays here. Windows passes on
    // the name of a list whenever it changes, so the name has the option in it.
    readonly property var read: options[popup.visible && highlightedIndex >= 0 ? highlightedIndex : currentIndex]

    implicitWidth: 230
    width: parent && parent.stretch ? parent.stretch : implicitWidth
    implicitHeight: 40
    leftPadding: 14
    rightPadding: 34
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    model: options
    textRole: "name"
    readonly property int place: options.findIndex(function(option) { return option.value === choice.chosen })
    currentIndex: place
    onModelChanged: currentIndex = Qt.binding(function() { return choice.place })  // another list goes to its first one
    onActivated: function(index) { choice.picked(options[index].value) }
    Keys.onShortcutOverride: function(event) { event.accepted = popup.visible && event.key === Qt.Key_Escape }  // the list, not the page
    Accessible.name: label + ": " + (read ? read.name : "")
    Accessible.description: read ? read.note : ""

    background: Rectangle {
        radius: 12
        color: choice.pressed || choice.popup.visible ? Theme.press : choice.hovered ? Theme.hover : Theme.glass
        border.width: choice.visualFocus ? 2 : 1
        border.color: choice.visualFocus ? Theme.ink : Theme.line
        opacity: choice.enabled ? 1 : 0.5
        Behavior on color { ColorAnimation { duration: Theme.quick } }
    }
    contentItem: Text {
        text: choice.displayText
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
        color: Theme.ink
        font.family: Theme.text
        font.pixelSize: 14
    }
    indicator: Icon {
        x: choice.width - width - 14
        anchors.verticalCenter: parent.verticalCenter
        text: "\uE70D"
        size: 11
        color: Theme.soft
    }
    delegate: T.ItemDelegate {
        id: option
        required property int index
        required property var modelData
        width: ListView.view.width
        height: words.implicitHeight + 18
        hoverEnabled: true
        highlighted: choice.highlightedIndex === index
        Accessible.name: modelData.name
        Accessible.description: modelData.note
        Accessible.selectable: true
        Accessible.selected: choice.currentIndex === index
        background: Rectangle { radius: 9; color: option.pressed ? Theme.press : option.highlighted ? Theme.hover : "transparent" }
        contentItem: Item {
            Column {
                id: words
                x: 12
                y: 9
                width: parent.width - 40
                Words { width: parent.width; text: option.modelData.name; font.weight: choice.currentIndex === option.index ? Font.DemiBold : Font.Normal }
                Words {
                    width: parent.width
                    visible: text !== ""
                    text: option.modelData.note
                    color: Theme.soft
                    font.family: Theme.small
                    font.pixelSize: 12
                }
            }
            Icon {
                anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                visible: choice.currentIndex === option.index
                text: "\uE73E"
                size: 13
                color: Theme.coral
            }
        }
    }
    popup: T.Popup {
        readonly property bool wide: choice.options.some(function(option) { return option.note !== "" })
        x: choice.width - width
        y: choice.height + 6
        width: Math.max(choice.width, wide ? 320 : 0)
        height: Math.min(list.contentHeight + 12, 330)
        padding: 6
        margins: 10
        onAboutToShow: choice.forceActiveFocus(Qt.PopupFocusReason)  // the arrows and Escape are for the list
        contentItem: ListView {
            id: list
            clip: true
            implicitHeight: contentHeight
            model: choice.delegateModel
            currentIndex: choice.highlightedIndex
            boundsBehavior: Flickable.StopAtBounds
        }
        background: Rectangle { radius: 14; color: Theme.sheet; border.width: 1; border.color: Theme.line }
        enter: Transition {
            NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick }
            NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: Theme.quick; easing.type: Easing.OutCubic }
        }
        exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.quick } }
    }
}
