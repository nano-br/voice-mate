import QtQuick

// One clock for everything that moves with the frames: quick in a conversation, slow while it rests.
Item {
    id: clock

    property bool running: true
    property Item fox
    readonly property bool lively: stage.speaking || ["hearing", "thinking", "starting"].indexOf(stage.phase) >= 0 || afterglow.running
    readonly property bool smooth: lively && pace.ease === 0  // a picture for every one of the screen

    visible: false

    function step(seconds) {
        const passed = Math.max(0, Math.min(0.1, seconds))  // the clock of the computer can be set, also back
        pulse.advance(passed)
        if (fox) fox.advance(passed)
    }
    function liven() { afterglow.restart() }
    // A hand on the fox is followed more closely, also where the processor draws it and it is otherwise spared.
    function handle() {
        handled.restart()
        liven()
    }
    // A mouse that moves over the fox is followed smoothly; Qt also reports one that stands still, which does not count.
    property point mouse
    function follow(at) {
        if (at.x === mouse.x && at.y === mouse.y) return
        mouse = at
        handle()
    }

    onRunningChanged: pace.forget()
    Connections {  // while its edge is dragged, everything in the window is laid out again for each picture
        target: clock.Window.window
        function onWidthChanged() { pace.forget() }
        function onHeightChanged() { pace.forget() }
    }

    FrameAnimation {
        property real due: 0
        running: clock.running && clock.smooth
        onTriggered: {
            pace.step(frameTime, pace.due(clock.Window.window))
            due += frameTime
            if (due >= 0.0125) {  // a 144 Hz screen gets every other frame
                clock.step(due)
                due = 0
            }
        }
    }
    Timer {
        property real last: 0
        interval: pace.ease < 2 ? (stage.asleep ? 70 : 33) : handled.running ? 33 : stage.asleep ? 100 : clock.lively ? 66 : 83
        repeat: true
        running: clock.running && !clock.smooth
        onRunningChanged: last = Date.now()
        onTriggered: {
            var now = Date.now()
            pace.step((now - last) / 1000, interval / 1000)
            clock.step((now - last) / 1000)
            last = now
        }
    }
    Timer { id: afterglow; interval: 2500 }
    Timer { id: handled; interval: 1000 }
    Connections {
        target: stage
        property string phase: ""
        function onChanged() { if (phase !== stage.phase) { phase = stage.phase; clock.liven() } }
        function onFinished() { clock.liven() }
    }
}
