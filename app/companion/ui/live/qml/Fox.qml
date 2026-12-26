import QtQuick
import VoiceMate.Live

// The fox on its spot: the puppet, its light and its reactions. `side` is the height of the whole picture.
Item {
    id: fox

    property real side: 480
    property bool slides: false  // it can be dragged along the taskbar
    property bool playful: false  // a click only plays with it
    property string act: stage.act
    property string mood: stage.mood
    readonly property var tone: Theme.tones[stage.tone]
    readonly property alias puppet: puppet
    signal stirred()  // it began to move by itself

    width: side * 0.94
    height: side

    function advance(seconds) { puppet.advance(seconds) }
    // a point of the window, to follow with the eyes, or something that has just appeared there
    function watch(x, y) { const at = seen(x, y); puppet.look(at.x, at.y) }
    function notice(x, y) { const at = seen(x, y); puppet.notice(at.x, at.y); stirred() }
    function seen(x, y) { return Qt.point((x - fox.x - width * 0.42) / (side * 0.9), (fox.y + side * 0.34 - y) / (side * 0.9)) }
    function play(clip) { puppet.play(clip); stirred() }
    function poke() {
        if (playful) play(Math.random() < 0.5 ? "hop" : "wave")
        else if (!stage.talking) stage.talk()
        else if (stage.speaking) stage.hush()
        else { puppet.startle(); play(Math.random() < 0.5 ? "hop" : "wave") }
    }

    FoxPuppet {
        id: puppet
        anchors.bottom: parent.bottom
        anchors.horizontalCenter: parent.horizontalCenter
        height: fox.side
        width: height * 1.36  // room for its tail, wherever it turns
        // A fur is soft: more points than these are only more work, and drawn by the processor there are fewer.
        readonly property real most: pace.ease < 2 ? 1000 : 300
        readonly property real points: height * Screen.devicePixelRatio > most ? most / Math.max(1, height) : 0
        fixedColorBufferWidth: Math.round(width * points)
        fixedColorBufferHeight: Math.round(height * points)
        opacity: ready ? 1 : 0  // it is read while the rest of the window is there already
        Behavior on opacity { NumberAnimation { duration: Theme.slow } }
        source: pulse
        act: fox.act
        mood: fox.mood
        rim: fox.tone[2]
        rimStrength: fox.tone[3]
        Behavior on rim { ColorAnimation { duration: Theme.slow } }
        Behavior on rimStrength { NumberAnimation { duration: Theme.slow } }
        Accessible.role: Accessible.Animation
        Accessible.name: stage.name + ": " + stage.status
    }

    Connections {
        target: stage
        function onNoted() { puppet.nod() }
        function onInterrupted() { puppet.startle() }
        function onFinished() { if (!stage.speaking) fox.play("hop") }
    }

    // A click talks to it. A hand that drags it takes it along the taskbar, or turns it around to see its other sides.
    MouseArea {
        property bool slid: false
        property real last: 0
        x: parent.width * 0.16; y: parent.height * 0.10; width: parent.width * 0.55; height: parent.height * 0.84
        cursorShape: Qt.PointingHandCursor
        preventStealing: true
        onPressed: mouse => { slid = false; last = mouse.x; if (fox.slides) shell.grab() }
        onPositionChanged: mouse => {
            if (!pressed) return
            if (fox.slides) { if (shell.slide()) slid = true; return }
            if (!slid && Math.abs(mouse.x - last) < 8) return
            slid = true
            puppet.spin((mouse.x - last) / fox.side)
            last = mouse.x
            fox.stirred()
        }
        onReleased: if (slid) { if (fox.slides) fox.play("hop"); else puppet.letGo() }
        onCanceled: puppet.letGo()
        onClicked: if (!slid) fox.poke()
    }
}
