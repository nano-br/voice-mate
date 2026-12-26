pragma Singleton
import QtQuick

// Colours, letters and rhythm of the live conversation.
QtObject {
    id: theme

    readonly property bool dark: shell.dark
    readonly property real motion: shell.motion  // 0 when the person asked Windows for less animation

    readonly property color base: dark ? "#0F0C18" : "#FAF7F4"
    readonly property color ink: dark ? "#F6F2FB" : "#221530"
    readonly property color soft: dark ? "#B3AAC6" : "#665B78"
    readonly property color faint: dark ? "#938AAA" : "#85799A"
    readonly property color glass: dark ? "#17FFFFFF" : "#CCFFFFFF"
    readonly property color glassStrong: dark ? "#24FFFFFF" : "#F2FFFFFF"
    readonly property color sheet: dark ? "#F21A1527" : "#F7FFFFFF"
    readonly property color line: dark ? "#1FFFFFFF" : "#1F221530"
    readonly property color hover: dark ? "#1FFFFFFF" : "#14221530"
    readonly property color press: dark ? "#33FFFFFF" : "#24221530"
    readonly property color coral: dark ? "#FF8A80" : "#D8504A"
    readonly property color mint: dark ? "#7FE0B4" : "#1C8A5B"
    readonly property color amber: dark ? "#FFC46B" : "#A86400"
    readonly property color honey: "#FFC05E"  // behind words

    // two lights for the room and one for the fur, for what is happening
    readonly property var tones: ({
        off: ["#5B4FB8", "#8E4C86", "#FFC9B8", 0.70],
        starting: ["#6C5BD6", "#B35E9E", "#FFC9B8", 0.90],
        asleep: ["#3B3560", "#54305E", "#A9A0E8", 0.35],
        attentive: ["#6C5BD6", "#B35E9E", "#FFB7A6", 0.90],
        hearing: ["#2F8FD8", "#6A5BE8", "#7CC4FF", 1.10],
        thinking: ["#7A4FE0", "#4F6EF7", "#B79CFF", 1.00],
        speaking: ["#E9798A", "#8E5BE0", "#FFA898", 1.05],
        muted: ["#4A4660", "#3A3650", "#9A96B0", 0.40],
        trouble: ["#C75B6A", "#7A4070", "#FF8A78", 0.80]
    })

    // Windows 11, or what Windows 10 has in their place
    readonly property bool variable: Qt.fontFamilies().indexOf("Segoe UI Variable") >= 0
    readonly property string display: variable ? "Segoe UI Variable Display" : "Segoe UI"
    readonly property string text: variable ? "Segoe UI Variable Text" : "Segoe UI"
    readonly property string small: variable ? "Segoe UI Variable Small" : "Segoe UI"
    readonly property string icons: Qt.fontFamilies().indexOf("Segoe Fluent Icons") >= 0 ? "Segoe Fluent Icons" : "Segoe MDL2 Assets"

    readonly property int quick: 140 * motion
    readonly property int normal: 260 * motion
    readonly property int slow: 620 * motion

    function alpha(colour, a) {
        var c = typeof colour === "string" ? Qt.color(colour) : colour
        return Qt.rgba(c.r, c.g, c.b, a)
    }
    function plain(text) { return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
}
