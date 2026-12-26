import QtQuick

// A movement that repeats while `item` can be seen, for who wants movement.
SequentialAnimation {
    required property Item item
    running: Theme.motion > 0 && pace.ease < 2 && item.visible && item.Window.visibility !== Window.Hidden && item.Window.visibility !== Window.Minimized
    loops: Animation.Infinite
}
