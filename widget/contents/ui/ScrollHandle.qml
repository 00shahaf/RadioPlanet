import QtQuick

/* A scroll bar whose handle always has the same size, however long the list gets. */
Item {
    id: bar
    required property Flickable list
    property color ink
    readonly property real range: Math.max(list.contentHeight - list.height, 0)
    readonly property real room: Math.max(height - handle.height, 1)

    anchors { right: parent.right; top: parent.top; bottom: parent.bottom }
    width: 10
    visible: range > 0

    Rectangle {
        id: handle
        anchors.right: parent.right
        width: area.containsMouse || area.pressed ? 6 : 4
        height: 36
        radius: width / 2
        y: bar.range > 0 ? Math.max(0, Math.min(1, (bar.list.contentY - bar.list.originY) / bar.range)) * bar.room : 0
        color: bar.ink
        opacity: area.pressed ? 0.6 : area.containsMouse || bar.list.moving ? 0.45 : 0.25
    }
    MouseArea {
        id: area
        property real grab: 0
        function go(at) { bar.list.contentY = bar.list.originY + Math.max(0, Math.min(1, (at - grab) / bar.room)) * bar.range; }
        anchors.fill: parent
        hoverEnabled: true
        preventStealing: true
        onPressed: mouse => {
            const inside = mouse.y >= handle.y && mouse.y <= handle.y + handle.height;
            grab = inside ? mouse.y - handle.y : handle.height / 2;
            if (!inside)
                go(mouse.y);
        }
        onPositionChanged: mouse => { if (pressed) go(mouse.y); }
    }
}
