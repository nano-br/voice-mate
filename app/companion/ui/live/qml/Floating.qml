import QtQuick

// Just the fox, over the other windows. It stands on the taskbar, and hides behind it to sleep.
Item {
    id: spot

    property bool alive: true
    property bool leaving: false
    property bool settled: false  // its first picture was shown, without the fox
    property bool risen: false  // only then, and when there is a fox to see or never will be, it comes up
    readonly property real side: Math.min(250, height * 0.5)
    readonly property bool asleep: stage.asleep
    readonly property bool awake: !asleep && !leaving
    readonly property bool hovered: pointer.hovered
    property bool closing: false
    readonly property string says: leaving ? ""
                                 : stage.trouble !== "" ? "trouble"
                                 : stage.asking ? "asks"
                                 : speaker.who !== "" ? speaker.who
                                 : stage.news !== "" ? "news"
                                 : (stage.hint !== "" && (hovered || greeting.running || stage.phase === "off")) ? "hint" : ""

    function step(seconds) { clock.step(seconds) }

    Connections {
        target: spot.Window.window
        enabled: !spot.settled
        function onFrameSwapped() { spot.settled = true; spot.rise() }
    }
    Connections { target: fox.puppet; function onReadyChanged() { spot.rise() } }
    function rise() { if (settled && (fox.puppet.ready || fox.puppet.failed)) risen = true }
    Clock { id: clock; running: spot.alive; fox: fox }
    Speaker { id: speaker; letters: words.font; across: bubble.most - 32 }
    HoverHandler {
        id: pointer
        onPointChanged: if (hovered) { fox.watch(point.position.x, point.position.y); clock.follow(point.position) }
        onHoveredChanged: { if (!hovered) fox.puppet.lookAway(); clock.liven() }
    }
    Timer { id: greeting; interval: 5000 }
    Timer {
        id: goodbye
        interval: 6000
        onTriggered: {
            if (stage.phase !== "off" || spot.leaving) return
            if (spot.hovered || stage.news !== "" || stage.asking) restart(); else spot.leave()
        }
    }
    Timer { id: away; interval: Theme.slow + 60; onTriggered: shell.left() }
    function leave() { leaving = true; away.restart() }
    function arrive() { away.stop(); goodbye.stop(); leaving = false; closing = false; greeting.restart(); clock.liven() }
    // from a conversation it goes to sleep, if it waits for its phrase; from there, out of the way
    function close() {
        if (stage.talking) { closing = true; shell.close() }
        else { shell.dismiss(); leave() }
    }
    Component.onCompleted: arrive()
    Connections {
        target: stage
        property bool talked: false
        function onChanged() {
            if (stage.talking && !talked) spot.arrive()
            if (!stage.talking && talked && stage.phase === "off") { if (spot.closing) spot.leave(); else goodbye.restart() }
            talked = stage.talking
        }
        function onNoted() { note.show() }
        function onTold() { spot.arrive(); goodbye.restart() }
    }

    // where the mouse is for the fox and not for the window behind it
    readonly property real reach: asleep ? side * 0.54 + (hovered ? 56 : 0) : side
    readonly property rect foxZone: leaving ? Qt.rect(0, 0, 0, 0) : Qt.rect(fox.x, height - reach, fox.width + side * 0.12, reach)
    readonly property rect bubbleZone: says === "" ? Qt.rect(0, 0, 0, 0)
                                                   : Qt.rect(bubble.x - 8, bubble.y - 8, bubble.width + 16, bubble.height + 30)
    onFoxZoneChanged: shell.shape(foxZone, bubbleZone)
    onBubbleZoneChanged: shell.shape(foxZone, bubbleZone)

    Fox {
        id: fox
        side: spot.side
        slides: true
        x: spot.width - width - side * 0.13
        y: spot.leaving || !spot.risen ? spot.height + 8 : spot.height - side * (spot.asleep ? 0.52 : 0.968)
        onStirred: clock.handle()
        Behavior on y { enabled: spot.settled; NumberAnimation { duration: Theme.slow; easing.type: spot.awake ? Easing.OutBack : Easing.InOutCubic; easing.overshoot: 1.1 } }
    }

    // --- what is being said -------------------------------------------------------------------

    Rectangle {
        id: bubble
        readonly property real most: spot.width - 24
        x: spot.width - width - 12
        y: spot.height - spot.side - height - 14
        width: inside.width + inside.edge * 2
        height: inside.height + inside.edge * 2 - 6
        radius: 20
        color: Theme.sheet
        border.width: 1
        border.color: spot.says === "asks" || spot.says === "trouble" ? Theme.alpha(Theme.amber, 0.65) : Theme.line
        opacity: spot.says === "" ? 0 : 1
        visible: opacity > 0
        scale: spot.says === "" ? 0.92 : 1
        transformOrigin: Item.BottomRight
        Behavior on opacity { NumberAnimation { duration: Theme.normal } }
        Behavior on scale { NumberAnimation { duration: Theme.normal; easing.type: Easing.OutBack } }
        Behavior on height { NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }

        Rectangle {  // it points at the fox
            x: fox.x + fox.width * 0.44 - bubble.x - 8
            y: parent.height - 9
            width: 16; height: 16
            rotation: 45
            color: parent.color
            border.width: 1
            border.color: parent.border.color
        }
        Rectangle {
            anchors { fill: parent; margins: 1 }
            radius: 19
            color: parent.color
        }
        Column {
            id: inside
            property string shows: ""
            readonly property int edge: spot.says === "asks" ? 5 : 16
            x: edge
            y: edge - 3
            spacing: 10
            width: spot.says === "asks" ? bubble.most - 10 : Math.min(bubble.most - 32, Math.max(60, words.visible ? words.implicitWidth : 0, trouble.visible ? trouble.width : 0))

            Text {
                id: words
                // the last words stay while the bubble fades
                readonly property string goal: spot.says === "hint" ? Theme.plain(stage.hint)
                                             : spot.says === "trouble" ? Theme.plain(stage.trouble)
                                             : spot.says === "news" ? Theme.plain(stage.news) : speaker.words
                onGoalChanged: if (spot.says !== "") text = goal
                visible: spot.says !== "asks"
                width: Math.min(implicitWidth, bubble.most - 32)
                textFormat: Text.StyledText
                wrapMode: Text.Wrap
                color: spot.says === "hint" ? Theme.soft : Theme.ink
                lineHeight: 1.1
                font.family: Theme.text
                font.pixelSize: 15
                font.weight: spot.says === "hint" ? Font.Normal : Font.DemiBold
                Accessible.name: spot.says === "hint" ? stage.hint : spot.says === "news" ? stage.news : speaker.plain
            }
            PillButton {
                id: trouble
                visible: spot.says === "trouble" && stage.remedyName !== ""
                main: true
                colour: Theme.honey
                text: stage.remedyName
                onClicked: stage.fix()
            }
            Repeater {
                model: stage.taskRows
                delegate: TaskCard {
                    width: inside.width
                    visible: first && spot.says === "asks"
                    tallest: spot.height - spot.side - 30
                    color: "transparent"
                    border.width: 0
                }
            }
        }
    }

    Rectangle {  // whose conversation this is, on the corner of the balloon
        x: bubble.x + 6
        y: bubble.y - height / 2
        width: signature.width + 14
        height: 22
        radius: 11
        color: Theme.sheet
        border.width: 1
        border.color: Theme.line
        opacity: bubble.opacity
        visible: opacity > 0
        Brand { id: signature; anchors.centerIn: parent; named: false; size: 13 }
    }

    // what it has just understood, while the person goes on
    Rectangle {
        id: note
        function show() {
            if (stage.noteRows.count === 0) return
            noteWords.text = stage.lastNote
            seen.restart()
        }
        function tell() {
            if (stage.adjusted === "") return
            noteWords.text = stage.adjusted
            seen.restart()
        }
        x: spot.width - width - 12
        y: bubble.y - (spot.says === "" ? -bubble.height + height : height + 8)
        width: Math.min(noteWords.implicitWidth + 48, spot.width - 24)
        height: 34
        radius: 17
        color: Theme.sheet
        border.width: 1
        border.color: Theme.line
        opacity: seen.running && spot.awake && spot.says !== "asks" ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.normal } }
        Timer { id: seen; interval: 3500 }
        readonly property string adjusted: stage.adjusted
        onAdjustedChanged: tell()
        Icon { x: 13; anchors.verticalCenter: parent.verticalCenter; text: "\uE73E"; size: 12; color: Theme.mint }
        Text {
            id: noteWords
            textFormat: Text.PlainText
            anchors { left: parent.left; leftMargin: 34; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
            elide: Text.ElideRight
            color: Theme.ink
            font.family: Theme.small
            font.pixelSize: 13
        }
    }

    // --- controls, only under the mouse ---------------------------------------------------------

    Rectangle {
        x: fox.x + fox.width * 0.42 - width / 2
        y: spot.asleep ? fox.y + spot.side * 0.06 - height : spot.height - height - 8
        width: buttons.implicitWidth + 12
        height: 44
        radius: 22
        color: Theme.sheet
        border.width: 1
        border.color: Theme.line
        opacity: spot.hovered && !spot.leaving ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
        Row {
            id: buttons
            anchors.centerIn: parent
            IconButton {
                size: 36
                glyph: stage.muted ? "\uEC54" : "\uE720"
                label: stage.muted ? _("Unmute the microphone") : _("Mute the microphone")
                lit: stage.muted
                visible: stage.talking
                onClicked: stage.mute(!stage.muted)
            }
            IconButton {
                size: 36
                glyph: stage.talking ? "\uE71A" : "\uE720"
                label: stage.talking ? _("End the conversation") : _("Talk")
                onClicked: stage.talk()
            }
            IconButton {
                size: 36
                glyph: "\uE740"
                label: _("Open the window")
                onClicked: shell.show("window")
            }
            IconButton {
                size: 36
                glyph: "\uE711"
                label: _("Close")
                onClicked: spot.close()
            }
        }
    }
}
