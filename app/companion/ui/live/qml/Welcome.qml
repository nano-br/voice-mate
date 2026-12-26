import QtQuick

// The first meeting. The companion says what to do; here it is done.
Glass {
    id: sheet

    property Item fox
    readonly property var files: ({
        hello: "StepHello.qml",
        claude: "StepClaude.qml",
        microphone: "StepMicrophone.qml",
        voice: "StepVoice.qml",
        call: "StepCall.qml",
        ready: "StepReady.qml"
    })
    readonly property bool last: welcome.step === "ready"

    radius: 26
    color: Theme.sheet

    function onward() {
        if (settling.running) return  // the second click of a double one is not for the next step
        settling.restart()
        if (last) welcome.finish(setup.complete)
        else welcome.next()
    }

    Timer { id: settling; interval: 500 }
    MouseArea { anchors.fill: parent; onClicked: sheet.forceActiveFocus() }
    Connections { target: welcome; function onCame() { if (sheet.fox) sheet.fox.play("wave") } }

    Flickable {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; bottom: foot.top; margins: 1 }
        clip: true
        contentWidth: width
        contentHeight: page.y + page.height + 20
        boundsBehavior: Flickable.StopAtBounds
        Loader {
            id: page
            x: Math.min(32, sheet.width * 0.06)
            y: 30
            width: body.width - x * 2
            source: sheet.files[welcome.step] || ""
            onLoaded: {
                body.contentY = 0
                if (item.fox !== undefined) item.fox = Qt.binding(function() { return sheet.fox })
                enter.restart()
            }
            transform: Translate { id: slide }
        }
    }
    ParallelAnimation {
        id: enter
        NumberAnimation { target: page; property: "opacity"; from: 0; to: 1; duration: Theme.normal }
        NumberAnimation { target: slide; property: "x"; from: 26; to: 0; duration: Theme.normal * 1.4; easing.type: Easing.OutCubic }
    }
    Scroll { target: body }

    Column {
        id: foot
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 18 }
        spacing: 12
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        DownloadBar { width: parent.width }
        Item {
            width: parent.width
            height: 42
            IconButton {
                anchors.verticalCenter: parent.verticalCenter
                visible: welcome.at > 0
                size: 40
                glyph: "\uE72B"
                glyphSize: 14
                label: _("Back")
                onClicked: welcome.back()
            }
            Row {  // in the middle, or as near to it as the button lets
                x: Math.min((parent.width - width) / 2, on.x - width - 14)
                anchors.verticalCenter: parent.verticalCenter
                spacing: 7
                Repeater {
                    model: welcome.count
                    Rectangle {
                        required property int index
                        anchors.verticalCenter: parent.verticalCenter
                        width: index === welcome.at ? 22 : 7
                        height: 7
                        radius: 3.5
                        color: index === welcome.at ? Theme.coral : index < welcome.at ? Theme.alpha(Theme.coral, 0.5) : Theme.press
                        Behavior on width { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
                        Behavior on color { ColorAnimation { duration: Theme.normal } }
                    }
                }
            }
            PillButton {
                id: on
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                implicitHeight: 42
                main: page.item ? page.item.eager : false
                text: page.item ? page.item.onward : ""
                onClicked: sheet.onward()
            }
        }
    }
}
