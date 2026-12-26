import QtQuick
import QtQuick.Templates as T

// The settings, beside the companion: what is changed is seen and heard at once.
Glass {
    id: sheet

    property string page: "companion"
    signal closed()
    signal turned(string page)

    readonly property var pages: [
        { page: "companion", file: "PaneCompanion.qml", glyph: "\uE77B" },
        { page: "sound", file: "PaneSound.qml", glyph: "\uE767", name: _("Sound") },
        { page: "phrase", file: "PanePhrase.qml", glyph: "\uE789", name: _("Call phrase") },
        { page: "conversation", file: "PaneConversation.qml", glyph: "\uE8F2", name: _("Conversation") },
        { page: "models", file: "PaneModels.qml", glyph: "\uE7B8", name: _("Models") }
    ]

    readonly property bool tight: width < 470  // only the page that is open says its name
    readonly property int folded: 38  // how wide the others are then
    property bool opened: false  // the first page comes with the sheet, the others by themselves

    radius: 26
    color: Theme.sheet

    MouseArea { anchors.fill: parent; onClicked: sheet.forceActiveFocus() }

    Row {
        id: tabs
        x: 12
        y: 12
        width: parent.width - 24 - close.width - 6
        Repeater {
            model: sheet.pages
            T.AbstractButton {
                id: tab
                required property var modelData
                readonly property bool current: sheet.page === modelData.page
                readonly property string title: modelData.name || setup.name  // the first one is about who it is
                width: !sheet.tight ? tabs.width / sheet.pages.length : current ? tabs.width - sheet.folded * (sheet.pages.length - 1) : sheet.folded
                height: sheet.tight ? 44 : 58
                Behavior on width { enabled: sheet.tight; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                hoverEnabled: true
                focusPolicy: Qt.TabFocus
                Accessible.role: Accessible.PageTab
                Accessible.name: title
                Accessible.selectable: true
                Accessible.selected: current
                onClicked: sheet.turned(modelData.page)
                background: Rectangle {
                    radius: 16
                    color: tab.current ? Theme.glassStrong : tab.pressed ? Theme.press : tab.hovered ? Theme.hover : "transparent"
                    border.width: tab.visualFocus ? 2 : tab.current ? 1 : 0
                    border.color: tab.visualFocus ? Theme.ink : Theme.line
                    Behavior on color { ColorAnimation { duration: Theme.quick } }
                }
                contentItem: Item {
                    clip: sheet.tight
                    Icon {
                        id: glyph
                        x: !sheet.tight ? (parent.width - width) / 2 : tab.current ? Math.max(12, (parent.width - width - 8 - name.implicitWidth) / 2) : (sheet.folded - width) / 2
                        y: sheet.tight ? (parent.height - height) / 2 : 9
                        text: tab.modelData.glyph
                        size: 19
                        color: tab.current ? Theme.coral : tab.hovered ? Theme.ink : Theme.soft
                    }
                    Text {
                        id: name
                        visible: !sheet.tight || tab.current
                        x: sheet.tight ? glyph.x + glyph.width + 8 : 2
                        y: sheet.tight ? (parent.height - height) / 2 : 33
                        width: sheet.tight ? Math.min(implicitWidth, parent.width - x - 8) : parent.width - 4
                        horizontalAlignment: Text.AlignHCenter
                        elide: Text.ElideRight
                        text: tab.title
                        textFormat: Text.PlainText
                        color: tab.current ? Theme.ink : Theme.soft
                        font.family: Theme.small
                        font.pixelSize: sheet.tight ? 13 : 12
                        font.weight: tab.current ? Font.DemiBold : Font.Normal
                    }
                }
                Tip { text: tab.title; visible: sheet.tight && !tab.current && (tab.hovered || tab.visualFocus) }
            }
        }
    }
    IconButton {
        id: close
        anchors { right: parent.right; rightMargin: 12; verticalCenter: tabs.verticalCenter }
        size: 38
        glyph: "\uE711"
        glyphSize: 13
        label: _("Back to the conversation")
        onClicked: sheet.closed()
    }

    Flickable {
        id: body
        anchors { fill: parent; topMargin: tabs.y + tabs.height + 6; bottomMargin: 1; leftMargin: 1; rightMargin: 1 }
        clip: true
        contentWidth: width
        contentHeight: pane.y + pane.height + 22
        boundsBehavior: Flickable.StopAtBounds
        Loader {
            id: pane
            x: 17
            y: trouble.visible ? trouble.height + 18 : 10
            width: body.width - 34
            source: sheet.pages.find(function(known) { return known.page === sheet.page }).file
            onLoaded: { body.contentY = 0; if (sheet.opened) enter.restart(); sheet.opened = true }
            transform: Translate { id: rise }
        }
        Words {
            id: trouble
            x: 24
            y: 10
            width: body.width - 48
            visible: text !== ""
            text: setup.problem
            color: Theme.amber
            Accessible.role: Accessible.AlertMessage
            Accessible.name: text
        }
    }
    ParallelAnimation {
        id: enter
        NumberAnimation { target: pane; property: "opacity"; from: 0; to: 1; duration: Theme.normal }
        NumberAnimation { target: rise; property: "y"; from: 14; to: 0; duration: Theme.normal * 1.3; easing.type: Easing.OutCubic }
    }
    Scroll { target: body }
}
