import QtQuick
import org.kde.plasma.private.volume as Volume

/*
 * How loud this widget's own sound is right now, from Plasma's volume control. It's the only file that uses that part of
 * Plasma: if it's missing or changes, this file fails to load, there are no bars, and the rest works as always.
 */
Item {
    id: sound

    readonly property real level: monitor.available ? monitor.volume : 0   // 0 to 1

    Volume.SinkInputModel { id: streams }
    Instantiator {
        id: all
        model: streams
        delegate: QtObject {
            required property var model
            readonly property var stream: model.PulseObject
        }
    }
    Volume.VolumeMonitor { id: monitor }

    // The newest stream of Plasma itself that's playing. It shows up a moment after the station starts.
    function attach() {
        let newest = null;
        for (let i = 0; i < all.count; i++) {
            const s = all.objectAt(i) && all.objectAt(i).stream;
            if (s && !s.corked && !s.virtualStream && (!newest || s.index > newest.index)
                && /plasma/i.test((s.client ? s.client.name : "") + JSON.stringify(s.properties)))
                newest = s;
        }
        if (newest && monitor.target !== newest)
            monitor.target = newest;
    }
    Timer { interval: 500; repeat: true; running: !monitor.available || !monitor.target; triggeredOnStart: true; onTriggered: sound.attach() }
}
