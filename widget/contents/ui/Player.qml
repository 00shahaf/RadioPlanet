import QtQuick
import QtMultimedia

/* Plays one live station at a time, tries again (and the station's other addresses) when it fails, and reads song titles. */
Item {
    id: player

    property var station: null
    property string status: "stopped"   // stopped, connecting, playing, error
    property real volume: 1
    property string song: ""
    property string artist: ""
    property int tries: 0
    property int turn: 0
    property string address: ""
    property bool titled: true          // this stream may send song titles
    property var request: null
    property var asking: null           // the playlist file being read
    property bool renewed: false        // has been given a newer address
    signal lost                         // two tries failed: a newer address would help, through renew()
    property int misses: 0              // title checks in a row that found none
    property int blanks: 0              // ... that found an empty one

    function play(which) {
        station = which;
        tries = 0;
        renewed = false;
        connect();
    }

    function renew(url) {
        if (status === "stopped" || renewed)
            return;
        station = Object.assign({}, station, { url: url, backups: [] });
        renewed = true;
        tries = Math.min(tries, 2);
        connect();
    }

    function stop() {
        turn++;
        status = "stopped";
        clear();
    }

    function normalSpeed() {
        hurry.stop();
        hurryMore.stop();
        media.playbackRate = 1;
    }

    function clear() {
        again.stop();
        patience.stop();
        tooSlow.stop();
        normalSpeed();
        media.stop();
        media.source = "";
        song = artist = "";
        if (request) {
            const old = request;
            request = null;
            old.abort();
        }
        if (asking) {
            const old = asking;
            asking = null;
            old.abort();
        }
    }

    function connect() {
        const mine = ++turn;
        clear();
        status = "connecting";
        titled = true;
        misses = blanks = 0;
        const all = [station.url].concat(station.backups || []);
        resolve(all[tries % all.length], found => {
            if (mine !== turn)
                return;
            address = found;
            media.source = found;
            media.play();
            patience.restart();
        });
    }

    function failed() {
        if (status === "stopped" || status === "error")
            return;
        turn++;
        clear();
        if (++tries > 4) {
            status = "error";
        } else {
            status = "connecting";
            again.interval = 1000 * Math.pow(2, tries - 1);
            again.restart();
            if (tries === 2 && !renewed)
                lost();
        }
    }

    // .pls and .m3u addresses are small text files that hold the real one.
    function resolve(url, done) {
        if (!/\.(pls|m3u)(\?|$)/i.test(url)) {
            done(url);
            return;
        }
        const x = asking = new XMLHttpRequest();
        tooSlow.restart();
        x.onreadystatechange = () => {
            if (x.readyState !== 4 || asking !== x)
                return;
            asking = null;
            tooSlow.stop();
            const found = /https?:\/\/[^\s<>"]+/.exec(x.responseText);
            done(found && !x.responseText.includes("#EXT-X-") ? found[0] : url);
        };
        x.open("GET", url);
        x.send();
    }

    // The player doesn't pass on song changes, so now and then this reads the stream just until the next title.
    function readTitle() {
        if (status !== "playing" || !titled || /\.m3u8/i.test(address))
            return;
        if (request) {   // the last check still has no answer
            const old = request;
            request = null;
            old.abort();
        }
        const x = new XMLHttpRequest(), mine = turn;
        let over = false, limit = 100000, seen = 0;
        function finish() {
            over = true;
            if (request === x)
                request = null;
            Qt.callLater(() => x.abort());   // never from inside its own signal: Qt crashes on that, and Plasma with it
        }
        request = x;
        x.onreadystatechange = () => {
            if (over || request !== x || x.readyState < 2)
                return;
            if (mine !== turn)
                return finish();
            if (x.readyState === 2) {
                const every = parseInt(x.getResponseHeader("icy-metaint"));   // a title fits after each this many bytes
                if (!(every > 0)) {
                    titled = false;
                    return finish();
                }
                limit = Math.min(Math.max(every * 3 + 5000, 50000), 100000);
            }
            if (x.readyState < 3)
                return;
            const text = x.responseText, found = /StreamTitle='([\s\S]*?)';/.exec(text.slice(Math.max(0, seen - 4200)));
            seen = text.length;
            if (found) {
                misses = 0;
                blanks = found[1].trim() ? 0 : blanks + 1;
                show(found[1]);
                finish();
            } else if (text.length > limit || x.readyState === 4) {
                if (++misses >= 2)
                    titled = false;   // this station doesn't send titles: stop looking
                finish();
            }
        };
        x.open("GET", address);
        x.setRequestHeader("Icy-MetaData", "1");
        // Reads it as plain bytes, since a title can be in UTF-8 or in an older encoding.
        if (x.overrideMimeType)
            x.overrideMimeType("text/plain; charset=iso-8859-1");
        x.send();
    }

    function show(title) {
        try {
            title = decodeURIComponent(escape(title));
        } catch (e) { /* not UTF-8: it's fine as it is */ }
        title = title.replace(/&amp;/g, "&").replace(/&#0?39;|&apos;/g, "'").replace(/&quot;/g, '"').replace(/\s[–—]\s/g, " - ")
            .replace(/^[\s\-–|]+|[\s\-–|]+$/g, "");
        const inner = /\btext="([^"]+)"/.exec(title);   // some networks wrap the song in ad-system details
        let first = "", second = title;
        if (inner) {
            first = title.split("text=")[0].replace(/[\s\-–]+$/, "");
            second = inner[1];
        } else if (!title || /^(https?:\/\/|\w+=)/.test(title) || title.toLowerCase() === station.name.toLowerCase()) {
            second = "";
        } else if (title.includes(" - ")) {
            first = title.slice(0, title.indexOf(" - "));
            second = title.slice(title.indexOf(" - ") + 3);
        }
        artist = first.trim();
        song = second.trim();
    }

    MediaPlayer {
        id: media
        audioOutput: AudioOutput { muted: media.playbackRate !== 1; volume: Math.pow(player.volume, 3) }   // cubic: even steps to the ear
        onPositionChanged: at => {
            if (at > 0 && player.status === "connecting") {
                player.normalSpeed();
                player.status = "playing";
                patience.stop();
                steady.restart();
                player.readTitle();
            }
        }
        onMediaStatusChanged: {
            if (mediaStatus === MediaPlayer.EndOfMedia)
                Qt.callLater(player.failed);
            else if (mediaStatus === MediaPlayer.BufferedMedia && player.status === "connecting")
                hurry.restart();
        }
        onErrorOccurred: (error, text) => { console.warn("Radio Planet:", player.station.name, text); Qt.callLater(player.failed); }
    }
    // Qt's player starts its clock at zero, but a live HLS stream starts where the broadcast is, up to minutes later, and
    // until the clock gets there nothing is heard. So the clock runs fast, muted, until the first sound.
    Timer {
        id: hurry
        interval: /m3u8/i.test(player.address) ? 50 : 3000
        onTriggered: {
            media.playbackRate = 40;
            hurryMore.restart();
        }
    }
    Timer { id: hurryMore; interval: 1500; onTriggered: media.playbackRate = 100 }
    // Sound stopped arriving without an error, such as when the internet drops: after 15 seconds, connect again.
    // Quiet music doesn't count, since the player's clock only stops when nothing comes in.
    Timer {
        property real clock: -1
        property int still: 0
        interval: 3000
        repeat: true
        running: player.status === "playing"
        onRunningChanged: { clock = -1; still = 0; }
        onTriggered: {
            still = media.position === clock ? still + 1 : 0;
            clock = media.position;
            if (still >= 5)
                player.failed();
        }
    }
    Timer { id: tooSlow; interval: 10000; onTriggered: player.failed() }
    Timer { id: patience; interval: 20000; onTriggered: player.failed() }
    Timer { id: steady; interval: 60000; onTriggered: player.tries = 0 }
    Timer { id: again; onTriggered: player.connect() }
    // Stations that keep sending empty titles are asked less and less often.
    Timer { interval: 20000 * Math.pow(2, Math.min(player.blanks, 4)); repeat: true; running: player.status === "playing" && player.titled; onTriggered: player.readTitle() }
}
