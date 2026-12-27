import QtQuick

// The whole window: the fox in the middle, what is being said under it, what it understood beside it.
Item {
    id: room

    property bool typing: false
    property bool pinned: false     // the person opened the panel
    property bool dismissed: false  // or closed it
    property bool alive: true       // the window is on the screen
    property string page: ""        // of the settings, or "welcome"; "" is the conversation alone
    property string settingsPage: "companion"  // the last one
    property bool greeted: true     // in the welcome it says hello before there is anything to do

    readonly property bool wide: width >= 860
    readonly property int things: stage.noteRows.count + stage.taskRows.count
    readonly property bool guided: page === "welcome"
    readonly property bool sheeted: page !== "" && (!guided || greeted)
    readonly property string visiting: !alive ? "" : guided ? welcome.step : page
    readonly property bool beside: wide && page === "" && (pinned || !dismissed && things > 0)
    readonly property bool over: !wide && page === "" && pinned
    readonly property int margin: wide ? 22 : 14
    readonly property real grow: Math.max(1, Math.min(1.35, height / 860))  // of the controls, on a large screen
    readonly property bool asksHere: stage.asking && !beside && !over && page === ""  // there is no panel for them
    readonly property bool docked: !guided && (wide || !sheeted)
    readonly property real panelWidth: Math.min(392, Math.max(320, width * 0.29))
    readonly property real sheetWidth: wide ? Math.min(600, Math.max(480, width * 0.45)) : width - margin * 2
    readonly property real sheetHeight: Math.min(height * 0.66, height - header.height - 200)  // in a narrow window
    readonly property real theatre: sheeted && wide ? width - sheetWidth - margin : beside ? width - panelWidth - margin * 2 : width
    readonly property real ground: sheeted && !wide ? height - sheetHeight - margin : height  // what is left for the fox
    readonly property real floor: docked ? dock.top_ : ground - margin * 0.5
    readonly property bool arriving: setup.downloading && page === "" && !typing
    readonly property real shelf: arriving ? download.height + 14 : 0  // what the download takes, over the floor
    readonly property real crown: count.visible ? count.height + 6 : 0  // and the count of things, over the fox
    readonly property Item held: Window.activeFocusItem  // it has the keyboard
    readonly property real middle: glide.at

    property alias companion: fox
    property bool settled: false  // its first picture was shown: until then nothing glides, it is in its place
    onAliveChanged: if (!alive) settled = false
    Connections {
        target: room.Window.window
        enabled: room.alive && !room.settled
        function onFrameSwapped() { room.settled = true }
    }

    function step(seconds) { clock.step(seconds) }  // the pictures move it by hand
    function togglePanel() {
        if (beside || over) { pinned = false; dismissed = true }
        else { pinned = true; dismissed = false }
    }
    function write(text) {
        typing = true
        words.begin(text)
    }
    onPageChanged: {
        if (page === "") return
        const first = page === "welcome"  // not `guided`: it may not know yet
        sheet.welcomes = first
        if (!first) settingsPage = page
        greeted = !first || sheet.active || Theme.motion === 0
        sheet.active = true
        typing = false
        if (first) wave.wanted = true
    }
    onTypingChanged: if (!typing) forceActiveFocus()  // what cannot be seen would go on taking the letters
    onHeldChanged: Qt.callLater(keepKeyboard)  // later: taking it now would change what is being told
    function keepKeyboard() { if (held !== null && held === Window.contentItem) forceActiveFocus() }  // nothing has it
    function visit() { setup.visit(visiting) }
    onVisitingChanged: Qt.callLater(visit)
    Connections {
        target: welcome
        function onChanged() {
            if (welcome.step !== "") room.page = "welcome"
            else if (room.guided) room.page = ""
        }
    }
    Timer {
        id: wave
        property bool wanted: false
        interval: 500
        running: wanted && room.settled
        onTriggered: { wanted = false; fox.play("wave") }
    }
    Timer { interval: 3600; running: room.guided && !room.greeted && room.settled; onTriggered: room.greeted = true }

    QtObject {
        id: glide
        property real at: room.theatre / 2
        Behavior on at { enabled: room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
    }

    Clock { id: clock; running: room.alive; fox: fox }

    Aurora {
        anchors.fill: parent
        middle: Qt.point(room.middle, fox.y + fox.height * 0.46)
        foxSide: fox.side
        floorY: fox.y + fox.height * 0.955
    }
    HoverHandler {
        id: pointer
        onPointChanged: if (hovered) { fox.watch(point.position.x, point.position.y); clock.follow(point.position); bored.restart() }
        onHoveredChanged: if (!hovered) fox.puppet.lookAway()
    }
    Timer { id: bored; interval: 4000; onTriggered: fox.puppet.lookAway() }

    // What appears beside the fox, it turns to: a new card, or the settings when they open.
    function come(tasks, row) { Qt.callLater(turn, tasks, row) }  // later: the first card is what opens the panel
    function turn(tasks, row) {
        if (beside) { const at = panel.placeOf(tasks, row); fox.notice(at.x, at.y) }
        else if (asksHere) fox.notice(middle, questions.y)
        else if (count.visible) fox.notice(count.x + count.width / 2, count.y)
    }
    onSheetedChanged: if (sheeted && settled) fox.notice(wide ? width - sheetWidth * 0.6 : middle, wide ? height * 0.42 : height - sheetHeight * 0.6)
    Connections {
        target: stage.noteRows
        enabled: room.alive && room.settled && room.page === ""
        function onRowsInserted(parent, first) { room.come(false, first) }
    }
    Connections {
        target: stage.taskRows
        enabled: room.alive && room.settled && room.page === ""
        function onRowsInserted(parent, first) { room.come(true, first) }
    }

    Fox {
        id: fox
        x: room.middle - width * 0.48
        playful: room.page !== ""
        act: stage.act === "idle" && ["sound", "microphone"].indexOf(room.visiting) >= 0 || setup.recording === "listening"
             ? "listening" : stage.act
        onStirred: clock.handle()
        y: header.y + header.height + room.crown + Math.max(0, room.ground - header.height - under - side) * 0.42
        readonly property real below: room.asksHere ? questions.height : stage.trouble !== "" ? trouble.height + 16 : captions.wanted
        readonly property real under: (room.docked ? dock.height * room.grow + room.margin : 0) + below + (room.typing ? 66 : 0) + room.shelf + room.crown + room.margin + 20
        side: Math.max(130, Math.min(room.ground * 0.63, room.theatre * 0.94, room.ground - header.height - under))
        Behavior on side { enabled: room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
        Behavior on y { enabled: room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
    }

    Captions {
        id: captions
        width: Math.min(room.theatre - room.margin * 2, Math.max(420, room.theatre * 0.80), 980)
        x: room.middle - width / 2
        y: Math.min(fox.y + fox.height + 6, room.lowest - height)
        letter: Math.max(room.docked || room.wide ? 20 : 17, Math.min(40, Math.min(room.theatre / 30, room.height / 26)))
        opacity: stage.trouble === "" && !room.asksHere ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
    }
    readonly property real lowest: (typing ? words.y : floor - shelf) - (docked ? 12 : 0)  // of what is said
    TroubleBar {
        id: trouble
        most: room.theatre - room.margin * 2
        x: room.middle - width / 2
        y: Math.min(fox.y + fox.height + 18, room.lowest - height)
    }
    DownloadBar {
        id: download
        width: Math.min(440, room.theatre - room.margin * 2)
        x: room.middle - width / 2
        y: room.floor - height - 14
        opacity: room.arriving ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
    }

    // what needs an answer comes first when there is no room for the panel, one question at a time
    Column {
        id: questions
        width: Math.min(420, room.width - room.margin * 2)
        x: room.middle - width / 2
        y: (room.typing ? words.y : dock.top_) - height - 12
        visible: room.asksHere
        Repeater {
            model: stage.taskRows
            delegate: TaskCard {
                width: parent.width
                visible: first
                tallest: (room.typing ? words.y : dock.top_) - header.y - header.height - room.crown - 24
                color: Theme.sheet
            }
        }
    }

    Notice {
        z: 2  // over the panel: it is where the change is seen
        most: room.theatre - room.margin * 2
        x: room.theatre >= 560 ? header.x : room.middle - width / 2  // off the ears of the fox when it can
        y: header.y + header.height + 6 + (count.visible ? count.height + 6 : 0)
    }

    PillButton {
        id: count
        x: room.middle - width / 2
        y: header.y + header.height + 6
        visible: !room.beside && !room.over && room.page === "" && room.things > 0
        implicitHeight: 32
        text: stage.things
        onClicked: room.togglePanel()
    }

    TextBar {
        id: words
        z: 1  // these stay over the panel, that leaves them their place
        width: Math.min(560, room.theatre - room.margin * 2)
        x: room.middle - width / 2
        y: dock.top_ - (room.typing ? height + 12 : 0)
        opacity: room.typing ? 1 : 0
        visible: opacity > 0
        onClosed: room.typing = false
        Behavior on y { enabled: room.settled; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.quick } }
    }
    Dock {
        id: dock
        z: 1
        x: room.middle - width / 2
        opacity: room.docked ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
        anchors { bottom: parent.bottom; bottomMargin: room.margin }
        scale: room.grow
        transformOrigin: Item.Bottom
        readonly property real top_: y + height * (1 - scale)
        typing: room.typing
        panelOpen: room.beside || room.over
        onTypingAsked: if (room.typing) room.typing = false; else room.write("")
        onPanelAsked: { room.page = ""; room.togglePanel() }
    }

    // the panel: beside the fox, or over it in a narrow window
    Rectangle {
        anchors.fill: parent
        color: Theme.sheet
        opacity: room.over ? 0.97 : 0
        visible: opacity > 0
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
        MouseArea { anchors.fill: parent; onClicked: room.togglePanel() }
    }
    SidePanel {
        id: panel
        width: room.wide ? room.panelWidth : room.width - room.margin * 2
        x: room.wide ? room.width - (room.beside ? width + room.margin : -10) : room.margin
        anchors { top: header.bottom; topMargin: 10; bottom: parent.bottom; bottomMargin: room.wide ? room.margin : dock.height + room.margin * 2 + (room.typing ? words.height + 12 : 0) }
        opacity: room.beside || room.over ? 1 : 0
        visible: opacity > 0
        Behavior on x { enabled: room.wide && room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
    }

    // the settings or the first meeting: beside the fox, or under it in a narrow window
    Component { id: settings; SettingsSheet { page: room.settingsPage; onTurned: function(page) { room.page = page } onClosed: room.page = "" } }
    Component { id: meeting; Welcome { fox: room.companion } }
    Loader {
        id: sheet
        property bool welcomes: false
        active: false
        sourceComponent: welcomes ? meeting : settings
        width: room.sheetWidth
        readonly property real above: header.y + header.height + 6
        readonly property real tall: room.height - above - room.margin
        height: room.wide ? (welcomes ? Math.min(tall, 740) : tall) : room.sheetHeight
        x: room.wide ? room.width - (room.sheeted ? width + room.margin : -10) : room.margin
        y: room.wide ? above + (tall - height) / 2 : room.height - (room.sheeted ? height + room.margin : -10)
        opacity: room.sheeted ? 1 : 0
        visible: opacity > 0
        onVisibleChanged: if (!visible && room.page === "") active = false
        Behavior on x { enabled: room.wide && room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
        Behavior on y { enabled: !room.wide && room.settled; NumberAnimation { duration: Theme.slow; easing.type: Easing.InOutCubic } }
        Behavior on opacity { enabled: room.settled; NumberAnimation { duration: Theme.normal } }
    }

    Header {
        id: header
        guided: room.guided
        settled: room.settled
        grow: room.grow
        middle: room.middle - x
        onSkipped: welcome.finish(false)
        y: 6
        anchors { left: parent.left; leftMargin: room.margin; right: parent.right; rightMargin: room.margin }
        spare: caption.visible ? caption.width - room.margin + 8 : 0
        onSettingsAsked: room.page = room.page === "" ? room.settingsPage : ""
    }
    CaptionButtons {
        id: caption
        anchors.right: parent.right
        height: header.y * 2 + header.height
        visible: shell.captioned && shell.look !== "full"
    }
    readonly property rect titleZone: Qt.rect(0, 0, header.x + header.free - 6, header.y + header.height)
    readonly property rect maximiseZone: caption.maximiseZone
    onTitleZoneChanged: shell.caption(titleZone, maximiseZone)
    onMaximiseZoneChanged: shell.caption(titleZone, maximiseZone)

    Shortcut {
        sequence: "Space"
        // a button that has the keyboard is pressed with it
        enabled: !room.typing && room.page === "" && !(room.held && room.held.visible && room.held.visualFocus)
        onActivated: stage.speaking ? stage.hush() : stage.talk()
    }
    Shortcut { sequence: "Ctrl+M"; onActivated: stage.mute(!stage.muted) }
    Shortcut { sequence: "F11"; onActivated: shell.show(shell.look === "full" ? "window" : "full") }
    Shortcut {
        sequence: "Escape"
        enabled: room.over || shell.look === "full" || room.page !== "" && !room.guided && !setup.capturing
        onActivated: if (room.page !== "") room.page = ""; else if (room.over) room.togglePanel(); else shell.show("window")
    }
    focus: true
    Keys.onPressed: function(event) {
        var plain = event.modifiers === Qt.NoModifier || event.modifiers === Qt.ShiftModifier
        if (!room.typing && room.page === "" && plain && event.text.trim() !== "" && event.text.charCodeAt(0) > 32) {
            room.write(event.text)
            event.accepted = true
        }
    }
}
