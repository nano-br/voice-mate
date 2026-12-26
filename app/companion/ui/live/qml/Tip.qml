import QtQuick
import QtQuick.Templates as T

T.ToolTip {
    id: tip

    readonly property bool above: parent ? parent.mapToItem(null, 0, 0).y > 60 : true

    x: parent ? (parent.width - implicitWidth) / 2 : 0
    y: above ? -implicitHeight - 8 : (parent ? parent.height + 8 : 0)
    implicitWidth: words.implicitWidth + 22
    implicitHeight: words.implicitHeight + 13
    margins: 8
    delay: 500
    closePolicy: T.Popup.CloseOnPressOutsideParent  // Escape is for the window

    contentItem: Text {
        id: words
        text: tip.text
        textFormat: Text.PlainText
        color: Theme.ink
        font.family: Theme.small
        font.pixelSize: 12
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle { radius: 9; color: Theme.sheet; border.width: 1; border.color: Theme.line }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.quick } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.quick } }
}
