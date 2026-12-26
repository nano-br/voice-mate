import QtQuick

// One setting: its name, what it does and the control that changes it.
Item {
    id: setting

    property string title
    property string about
    property color aboutColour: Theme.soft
    property bool stacked: width < 400  // the control goes under the words
    property bool first: y === 0        // nothing above to be apart from
    default property alias control: place.data

    width: parent ? parent.width : 0
    height: (stacked ? words.height + (place.width > 0 ? place.height + 10 : 0) : Math.max(words.height, place.height)) + 26

    Rectangle {
        visible: !setting.first
        x: 18
        width: parent.width - 36
        height: 1
        color: Theme.line
    }
    Column {
        id: words
        x: 18
        y: 13 + (setting.stacked ? 0 : (setting.height - 26 - height) / 2)
        width: parent.width - 36 - (setting.stacked || place.width === 0 ? 0 : place.width + 18)
        spacing: 2
        Words { width: parent.width; text: setting.title; font.weight: Font.DemiBold; visible: text !== "" }
        Words {
            width: parent.width
            visible: text !== ""
            text: setting.about
            color: setting.aboutColour
            font.pixelSize: 13
        }
    }
    Item {
        id: place
        readonly property real stretch: setting.stacked ? setting.width - 36 : 0  // what a control may take
        x: setting.stacked ? 18 : parent.width - width - 18
        y: 13 + (setting.stacked ? words.height + 10 : (setting.height - 26 - height) / 2)
        width: childrenRect.width
        height: childrenRect.height
    }
}
