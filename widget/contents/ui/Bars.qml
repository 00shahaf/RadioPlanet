import QtQuick
import org.kde.kirigami as Kirigami

/* Loudness of the station, as it happens: each reading appears in the middle and moves out to both sides. */
Item {
    id: bars

    property bool moving: false     // a station is playing
    property real volume: 1         // the widget's own volume, which the bars shouldn't depend on
    property color color
    property var levels: []         // the newest first
    property real loudest: 0.1      // lately
    readonly property int half: Math.max(4, Math.floor((width + 4) / 20))

    opacity: 0.35
    onMovingChanged: if (moving) levels = []

    function read() {
        const gain = Math.pow(volume, 3), now = moving && source.item && gain > 0 ? Math.min(source.item.level / gain, 1) : 0;
        // Compared with the loudest moment of the last seconds, so quiet stations move as much as loud ones.
        loudest = Math.max(now, loudest * 0.995, 0.03);
        levels = [Math.pow(now / loudest, 2)].concat(levels.slice(0, half - 1));
    }

    Loader {
        id: source
        active: bars.moving
        source: "Sound.qml"
    }
    Timer {
        interval: 40
        repeat: true
        running: (bars.moving && source.status === Loader.Ready) || bars.levels.some(l => l > 0)
        onTriggered: bars.read()
    }
    Repeater {
        model: bars.half * 2
        Rectangle {
            required property int index
            readonly property int age: index < bars.half ? bars.half - 1 - index : index - bars.half
            readonly property real level: bars.levels[age] || 0
            visible: level > 0.01
            width: 6
            height: Math.max(width, Math.round(bars.height * level))
            x: Math.round(bars.width / 2) - bars.half * 10 + 2 + index * 10
            y: Math.round((bars.height - height) / 2)
            radius: 3
            color: bars.color
        }
    }
}
