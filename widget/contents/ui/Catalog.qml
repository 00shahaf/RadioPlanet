import QtQuick
import QtQml.WorkerScript
import "../code/data.js" as Data

/* Where stations come from: the files in contents/code, made by tools/gen_data.py. Nothing here needs the internet, but for freshAddress(). */
Item {
    id: catalog

    readonly property bool hebrew: /^(he|iw)/.test(Qt.locale().name)
    readonly property var countries: Data.countries
    readonly property int part: 200   // stations given at a time
    readonly property var israel: Data.israel.map(s => Object.assign({}, s, {
        name: hebrew ? s.he : s.name, about: hebrew ? s.aboutHe : s.about, other: hebrew ? s.name : s.he,
        logo: s.logo ? Qt.resolvedUrl(s.logo).toString() : "" }))
    readonly property var servers: ["de1.api.radio-browser.info", "de2.api.radio-browser.info", "fi1.api.radio-browser.info"]

    function countryName(code) {
        const found = countries.find(c => c[0] === code);
        return found ? found[1] : "";
    }

    function defaultCountry() {
        const here = Qt.locale().name.split("_").pop();
        return countryName(here) ? here : "US";
    }

    function key(u) { return u.replace(/^\w+:\/\//, "").split("?")[0].replace(/\/+$/, "").toLowerCase(); }
    function matching(items, text) {
        const t = text.toLowerCase();
        return items.filter(s => (s.name + " " + (s.other || "")).toLowerCase().includes(t));
    }

    /*
     * One part of the list, most listened first. [text]: what to search for, or ""; [cc]: the country, or "" for everywhere;
     * [from]: how many to skip; [without]: for everywhere, a country that was already searched.
     * done(stations, whether there's more); stations is null if it failed.
     */
    function next(text, cc, from, done, without) {
        if (cc === "IL")
            done(from === 0 ? (text ? matching(israel, text) : israel) : [], false);
        else if (cc)
            ask(cc, text, "", from, done);
        else if (text)
            ask("all", text, without || "", from, (found, more) => done(found && (from === 0 ? matching(israel, text).concat(found) : found), more));
        else if (from < 1000)
            ask("top", "", "", from, found => done(found, !!found));   // the first thousand are in a small file of their own
        else
            ask("all", "", "", from, done);
    }

    // The station files are read and searched by helpers beside the widget, at most one for a country and one for the
    // whole world. They're closed after a while without questions, which frees the memory.
    property var helpers: []
    property int question: 0
    Component {
        id: opener
        WorkerScript {
            property string file
            property var waiting: ({})
            onMessage: answer => {
                const done = waiting[answer.turn];
                delete waiting[answer.turn];
                if (done)
                    done(answer.stations.map(s => ({ uuid: catalog.longId(s.code), cc: s.cc, name: s.name, url: s.url, logo: s.logo, about: s.about })), answer.more);
            }
        }
    }
    Timer {
        id: idle
        interval: 30000
        onTriggered: {
            const old = catalog.helpers;
            catalog.helpers = [];
            for (const h of old) {
                const unanswered = Object.values(h.waiting);   // only if a file is damaged
                h.destroy();
                unanswered.forEach(done => done(null, false));
            }
        }
    }
    function ask(file, words, without, from, done) {
        let helper = helpers.find(h => h.file === file);
        if (!helper) {
            const replaced = helpers.filter(h => (h.file === "all") === (file === "all"));
            helper = opener.createObject(catalog, { file: file, source: Qt.resolvedUrl("../code/stations/" + file + ".mjs") });
            helpers = helpers.filter(h => !replaced.includes(h)).concat([helper]);
            replaced.forEach(h => h.destroy());
        }
        helper.waiting[++question] = done;
        helper.sendMessage({ turn: question, words: words, without: without, from: from, count: part });
        idle.restart();
    }

    /* The files hold ids in a short form. */
    function longId(code) {
        if (code[0] === "~")   // one of our additions
            return code.slice(1);
        const digits = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
        let hex = "", bits = 0, held = 0;
        for (const c of code) {   // 6 bits in, 4 bits out
            held = (held << 6 | digits.indexOf(c)) & 0xfff;
            bits += 6;
            while (bits >= 4 && hex.length < 32) {
                bits -= 4;
                hex += (held >> bits & 15).toString(16);
            }
        }
        return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
    }

    /*
     * The only thing asked of the radio-browser.info website: the address it has today for a station that doesn't answer.
     * Each of its servers gets 10 seconds; if none answers, nothing happens.
     */
    property var lookup: null
    function freshAddress(uuid, done, attempt) {
        const n = attempt || 0;
        if (lookup)
            lookup.stop();
        if (n >= servers.length || !/^[0-9a-f-]{36}$/.test(uuid))
            return;
        const x = new XMLHttpRequest();
        const mine = lookup = { stop: () => { lookup = null; slow.stop(); x.abort(); }, next: () => freshAddress(uuid, done, n + 1) };
        x.onreadystatechange = () => {
            if (x.readyState !== 4 || lookup !== mine)
                return;
            lookup = null;
            slow.stop();
            let found = null;
            try {
                found = JSON.parse(x.responseText)[0];
            } catch (e) { /* not an answer: try the next server */ }
            if (!found)
                mine.next();
            else if (/^https?:/.test(found.url_resolved || found.url))
                done(found.url_resolved || found.url);
        };
        x.open("GET", "https://" + servers[n] + "/json/stations/byuuid/" + uuid);
        x.setRequestHeader("User-Agent", "RadioPlanetWidget/0.2 (Linux)");
        x.send();
        slow.restart();
    }
    Timer {
        id: slow
        interval: 10000
        onTriggered: {
            const late = catalog.lookup;
            if (late) {
                late.stop();
                late.next();
            }
        }
    }

    /* A saved Israeli station as it is in the list now, in case its address changed since. */
    function current(station) {
        return israel.find(s => s.uuid === station.uuid) || station;
    }
}
