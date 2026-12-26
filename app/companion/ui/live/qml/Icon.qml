import QtQuick

Text {
    textFormat: Text.PlainText
    property int size: 18
    font.family: Theme.icons
    font.pixelSize: size
    color: Theme.ink
    horizontalAlignment: Text.AlignHCenter
    verticalAlignment: Text.AlignVCenter
    Accessible.ignored: true
}
