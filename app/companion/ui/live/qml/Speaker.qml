import QtQuick

// Who is speaking and their words, painted: what was already heard, or is certain, in full colour. Where each line
// ends is decided here, from the plain words: no word changes line because its colour did, and a long speech leaves
// by whole lines, at the top.
Item {
    id: speaker

    property alias letters: ruler.font
    property real across: 0  // the room for a line
    property int most: 3  // lines of the person's words: the last ones are shown
    property bool lingers: false  // the last answer stays a little after the voice
    readonly property string who: stage.heard !== "" ? "person"
                                : (stage.speaking || lingers) && pulse.caption !== "" ? "assistant" : ""
    readonly property string key: who === "assistant" ? "a" + pulse.piece : who
    readonly property string plain: who === "person" ? stage.heard : who === "assistant" ? pulse.caption : ""
    // a little less than there is: letters of two colours may take a hair more than the ruler says
    readonly property real room: across - letters.pixelSize * 0.5
    readonly property var lines: who === "person" ? broken(plain, room) : balanced(plain, room)  // where each begins
    readonly property int gone: who === "person" ? Math.max(0, lines.length - most) : 0  // lines that already left
    property real leaving: 1  // the strength of the line that goes next: there was more before it
    readonly property string words: {
        var painted = []
        for (var line = gone; line < lines.length; line++) painted.push(written(line))
        return painted.join("<br>")
    }

    visible: false
    onGoneChanged: fade.restart()

    FontMetrics { id: ruler }
    NumberAnimation { id: fade; target: speaker; property: "leaving"; from: 1; to: 0.5; duration: Theme.normal }

    function paint(text, strength) {
        return text === "" ? "" : "<font color=\"" + Theme.alpha(Theme.ink, strength) + "\">" + Theme.plain(text) + "</font>"
    }
    function written(line) {
        var from = lines[line], to = line + 1 < lines.length ? lines[line + 1] : plain.length
        while (to > from && plain[to - 1] === " ") to--
        var sure = Math.max(from, Math.min(to, who === "person" ? stage.stable : pulse.said))
        var strength = line === 0 || line > gone ? 1 : line === gone ? leaving : 0.5
        return paint(plain.slice(from, sure), strength) + paint(plain.slice(sure, to), (who === "person" ? 0.62 : 0.42) * strength)
    }

    // Words, and the characters of the languages that do not put spaces between them, with their punctuation.
    function broken(text, room) {
        var begins = [0], from = 0, word
        var words = /[\u201c\uff08\u300a\u300c]?[\u3040-\u30ff\u3400-\u9fff][\u201d\u3001\u3002\u300b\u300d\uff01\uff09\uff0c\uff1a\uff1b\uff1f]*\s*|[^\s\u3040-\u30ff\u3400-\u9fff]+\s*/g
        while ((word = words.exec(text)) !== null) {
            var end = word.index + word[0].replace(/\s+$/, "").length
            if (word.index > from && ruler.advanceWidth(text.slice(from, end)) > room) {
                from = word.index
                begins.push(from)
            }
        }
        return begins
    }
    // Lines of about the same length, instead of a last one with a single word: for what is known from the start.
    function balanced(text, room) {
        var best = broken(text, room), low = room / 2, high = room
        while (best.length > 1 && high - low > 8) {
            var middle = (low + high) / 2, lines = broken(text, middle)
            if (lines.length > best.length) low = middle
            else { high = middle; best = lines }
        }
        return best
    }

    Connections {
        target: stage
        function onChanged() {
            if (stage.speaking) { speaker.lingers = true; rest.stop() }
            else if (speaker.lingers && !rest.running) rest.start()
        }
    }
    Timer { id: rest; interval: 6000; onTriggered: speaker.lingers = false }
}
