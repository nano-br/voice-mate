import QtQuick

// One step of the first meeting: a title, a few words and what there is to choose.
Column {
    id: step

    property string title
    property string words
    property string onward: _("Go on")     // the button that goes to the next one
    property bool eager: true              // it is what we hope they do
    default property alias content: rows.data

    width: parent ? parent.width : 0
    spacing: 18

    Column {
        width: parent.width
        spacing: 8
        Text {
            width: parent.width
            text: step.title
            textFormat: Text.PlainText
            color: Theme.ink
            wrapMode: Text.Wrap
            font.family: Theme.display
            font.pixelSize: 30
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
        }
        Words {
            width: parent.width
            visible: text !== ""
            text: step.words
            color: Theme.soft
            font.pixelSize: 15
            lineHeight: 1.18
        }
    }
    Column { id: rows; width: parent.width; spacing: 18 }
}
