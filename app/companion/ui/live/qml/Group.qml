import QtQuick

// Settings that belong together, on one card.
Column {
    id: group

    property string title
    default property alias settings: rows.data

    width: parent ? parent.width : 0
    spacing: 8

    Words {
        visible: group.title !== ""
        leftPadding: 6
        text: group.title
        color: Theme.soft
        font.family: Theme.small
        font.pixelSize: 12
        font.weight: Font.DemiBold
        Accessible.role: Accessible.Heading
    }
    Glass {
        width: parent.width
        height: rows.height
        Column { id: rows; width: parent.width }
    }
}
