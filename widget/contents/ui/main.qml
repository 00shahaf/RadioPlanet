import QtQuick
import QtQuick.Layouts
import QtQuick.Templates as T
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PC
import org.kde.kirigami as Kirigami

/* Live radio in a widget. It's complete on its own: it finds, plays and remembers stations by itself. */
PlasmoidItem {
    id: root

    readonly property string donateUrl: "https://www.paypal.com/ncp/payment/UP2TTYZWYGVGJ"

    property string page: "stations"    // stations, countries, add
    property string list: "favorites"   // favorites, popular
    property string search: ""
    property var stations: []
    property var queue: []              // the list the station was started from, for next and previous
    property bool loading: false
    property bool failed: false
    property int turn: 0

    readonly property var favorites: read(conf.favorites, [])
    readonly property var custom: read(conf.custom, [])
    readonly property var radio: engine.item
    readonly property bool broken: engine.status === Loader.Error   // Qt Multimedia isn't installed
    readonly property var station: (radio && radio.station) || saved
    readonly property var saved: conf.last ? catalog.current(read(conf.last, { uuid: "", name: "" })) : null
    readonly property string status: radio ? radio.status : "stopped"
    readonly property bool playing: status === "playing" || status === "connecting"
    readonly property string country: conf.country === "world" ? "" : conf.country || catalog.defaultCountry()
    readonly property string countryName: country ? catalog.countryName(country) : i18n("Worldwide")
    readonly property bool favorite: !!station && favorites.some(s => s.uuid === station.uuid)

    function read(text, otherwise) {
        try {
            return JSON.parse(text) || otherwise;
        } catch (e) {
            return otherwise;
        }
    }

    /* [stay]: the same list after a small change, so it keeps its place; other lists start at the top. */
    function load(stay) {
        const mine = ++turn;
        failed = false;
        growing = false;
        ended = true;
        if (!search && list === "favorites") {
            loading = false;
            put(favorites.concat(custom.filter(c => !favorites.some(f => f.uuid === c.uuid))), stay);
            return;
        }
        loading = true;
        if (search) {
            // The user's own stations, then the chosen country, then everywhere else.
            put(catalog.matching(custom, search));
            abroad = country === "";
            fetched = 0;
            ended = false;
            more();
            return;
        }
        put([]);
        catalog.next("", country, 0, (found, goesOn) => {
            if (mine !== turn)
                return;
            loading = false;
            failed = found === null;
            put(found || []);
            fetched = catalog.part;
            ended = !goesOn;
        });
    }

    property int fetched: 0         // how far into the list this is
    property bool ended: true
    property bool abroad: false     // a search that's done with the chosen country
    property bool growing: false
    property var known: new Set()   // ids and addresses of the stations in the list

    // The list on screen follows this by position, so that adding to its end leaves the rest alone.
    ListModel { id: rows }

    signal emptying
    signal filled(bool stay)

    function put(list, stay) {
        emptying();
        rows.clear();
        stations = [];
        known = new Set();
        add(list);
        filled(stay === true);
    }

    function add(list) {
        for (const s of list) {
            known.add(s.uuid);
            known.add(catalog.key(s.url));
        }
        stations = stations.concat(list);
        rows.append(list.map(() => ({ row: 0 })));
    }

    /* Adds the next part of the list, when it's scrolled to the end. */
    function more() {
        if (ended || growing || (list === "favorites" && !search))
            return;
        const mine = turn;
        growing = true;
        catalog.next(search, search && abroad ? "" : country, fetched, (found, goesOn) => {
            if (mine !== turn)
                return;
            growing = false;
            loading = false;
            if (!found) {
                failed = stations.length === 0;   // otherwise, scrolling on tries this part again
                return;
            }
            fetched += catalog.part;
            if (!goesOn) {
                if (search && !abroad) {
                    abroad = true;   // the chosen country is done: now everywhere else
                    fetched = 0;
                } else {
                    ended = true;
                }
            }
            add(found.filter(s => !known.has(s.uuid) && !known.has(catalog.key(s.url))));
            // Too few to scroll: go straight on to the rest of the world.
            if (search && stations.length < 30)
                more();
        }, country);
        loading = growing && stations.length === 0;
    }

    function chooseCountry(code) {
        page = "stations";
        search = "";
        list = "popular";
        conf.country = code;
        load();
    }

    function play(which, from) {
        if (!which)
            return;
        engine.active = true;
        if (!radio)
            return;
        const now = catalog.current(which);
        if (from)
            queue = from;
        conf.last = JSON.stringify(now);
        radio.play(now);
    }

    /* A directory station that doesn't answer may have moved: this looks up its address today, and keeps it. */
    function findAgain() {
        const lost = radio.station;
        catalog.freshAddress(lost.uuid, url => {
            if (url === lost.url || !radio.station || radio.station.uuid !== lost.uuid)
                return;
            const moved = s => s && s.uuid === lost.uuid ? Object.assign({}, s, { url: url }) : s;
            conf.favorites = JSON.stringify(favorites.map(moved));
            conf.last = JSON.stringify(moved(read(conf.last, null)));
            radio.renew(url);
        });
    }

    function toggle() {
        if (playing)
            radio.stop();
        else
            play(station);
    }

    function skip(step) {
        const from = queue.length ? queue : stations, at = station ? from.findIndex(s => s.uuid === station.uuid) : -1;
        if (from.length)
            play(from[at < 0 ? 0 : (at + step + from.length) % from.length], from);
    }

    function toggleFavorite(which) {
        const rest = favorites.filter(s => s.uuid !== which.uuid);
        conf.favorites = JSON.stringify(rest.length < favorites.length ? rest : favorites.concat([which]));
        if (list === "favorites" && !search)
            load(true);
    }

    function addStation(name, link) {
        const url = /^\w+:\/\//.test(link) ? link : "http://" + link;
        const made = { uuid: "my-" + Date.now(), cc: "", name: name || url.replace(/^\w+:\/\/(www\.)?/, "").split(/[\/:]/)[0], url: url, logo: "", about: i18n("Added by you") };
        conf.custom = JSON.stringify(custom.concat([made]));
        list = "favorites";
        page = "stations";
        load();
        play(made, stations);
    }

    function removeStation(which) {
        conf.custom = JSON.stringify(custom.filter(s => s.uuid !== which.uuid));
        conf.favorites = JSON.stringify(favorites.filter(s => s.uuid !== which.uuid));
        load(true);
    }

    function setVolume(v) { conf.volume = Math.max(0, Math.min(1, v)); }

    onListChanged: load()
    onSearchChanged: load()
    onCountryChanged: if (list === "popular" || search) load()
    Component.onCompleted: {
        if (favorites.length + custom.length === 0)
            list = "popular";   // nothing saved yet: show something to play
        else
            load();
    }

    Looks { id: looks }
    Catalog { id: catalog }
    Loader {
        id: engine
        source: "Player.qml"
        active: false   // loaded at the first play, since the sound system takes memory
        Connections { target: engine.item; function onLost() { root.findAgain(); } }
        Binding { target: engine.item; property: "volume"; value: root.conf.volume; when: engine.status === Loader.Ready }
    }

    Plasmoid.icon: "radio"
    Plasmoid.status: playing ? PlasmaCore.Types.ActiveStatus : PlasmaCore.Types.PassiveStatus
    toolTipMainText: station ? station.name : "Radio Planet"
    toolTipSubText: playing ? ([radio.artist, radio.song].filter(x => x).join(" – ") || station.about || "") : i18n("Middle-click to play")
    switchWidth: Kirigami.Units.gridUnit * 10
    switchHeight: Kirigami.Units.gridUnit * 7

    compactRepresentation: MouseArea {
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        hoverEnabled: true
        Accessible.name: "Radio Planet"
        Accessible.role: Accessible.Button
        onClicked: mouse => { if (mouse.button === Qt.MiddleButton) root.toggle(); else root.expanded = !root.expanded; }
        property real turned: 0
        onWheel: wheel => {
            turned += wheel.angleDelta.y;
            if (Math.abs(turned) < 120)
                return;
            root.setVolume(root.conf.volume + (turned > 0 ? 0.05 : -0.05));
            turned = 0;
        }
        Kirigami.Icon {
            anchors.fill: parent
            source: Qt.resolvedUrl("../pictures/radio-world.svg")
            active: parent.containsMouse
            opacity: root.playing ? 1 : 0.75
        }
        Rectangle {
            visible: root.playing
            anchors { right: parent.right; bottom: parent.bottom }
            width: Math.max(6, parent.height / 4)
            height: width
            radius: width / 2
            color: Kirigami.Theme.positiveTextColor
            border { width: 1; color: Kirigami.Theme.backgroundColor }
        }
    }

    // The look, from the widget's settings.
    readonly property var conf: Plasmoid.configuration
    readonly property var colors: conf.look === "custom" ? { background: conf.customBackground, text: conf.customText, accent: conf.customAccent }
        : looks.sets[conf.look] || { background: Kirigami.Theme.backgroundColor, text: Kirigami.Theme.textColor, accent: Kirigami.Theme.highlightColor }
    readonly property color ink: colors.text
    readonly property color accent: colors.accent
    readonly property color paper: colors.background
    function shade(amount) { return Qt.rgba(ink.r, ink.g, ink.b, amount); }

    // It draws its own background, so Plasma's is off.
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground

    fullRepresentation: Item {
        id: full
        Layout.minimumWidth: Kirigami.Units.gridUnit * 13
        Layout.minimumHeight: Kirigami.Units.gridUnit * 8
        Layout.preferredWidth: Kirigami.Units.gridUnit * 18
        Layout.preferredHeight: Kirigami.Units.gridUnit * (root.conf.showList ? 27 : 13)

        // With the list switched off, the pages for choosing a country and adding a station still open over the player.
        readonly property bool small: !(root.conf.showList && height > Kirigami.Units.gridUnit * 16)
        function open(page) {
            field.text = "";
            root.search = "";
            root.page = root.page === page ? "stations" : page;
        }
        // Not in the list's own entries: clearing the search box rebuilds that list and removes the clicked one.
        function pickCountry(code) {
            field.text = "";
            root.chooseCountry(code);
        }
        readonly property bool listed: !small || root.page !== "stations"
        // See-through over a busy wallpaper, text needs a little help.
        readonly property color edge: root.conf.solidity < 50 ? Qt.rgba(root.paper.r, root.paper.g, root.paper.b, 0.75) : "transparent"

        Kirigami.Theme.inherit: false
        Kirigami.Theme.textColor: root.ink
        Kirigami.Theme.backgroundColor: root.paper
        Kirigami.Theme.highlightColor: root.accent

        component Words: Text {
            color: root.ink
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Kirigami.Theme.defaultFont.family
            font.pointSize: Kirigami.Theme.defaultFont.pointSize
            style: full.edge.a > 0 ? Text.Outline : Text.Normal
            styleColor: full.edge
        }

        // Scrolling stays in the widget, also where there's nothing (more) to scroll; otherwise the desktop behind it would move.
        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.NoButton
            onWheel: wheel => { wheel.accepted = true; }
        }
        Rectangle {
            anchors.fill: parent
            radius: root.conf.radius
            color: Qt.rgba(root.paper.r, root.paper.g, root.paper.b, root.conf.solidity / 100)
            border { width: root.conf.border ? 1 : 0; color: root.shade(0.14) }
        }

        ColumnLayout {
            visible: root.broken
            anchors.centerIn: parent
            width: parent.width - Kirigami.Units.gridUnit * 3
            spacing: Kirigami.Units.largeSpacing
            Words { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; font.bold: true; text: i18n("Sound support is missing") }
            Words { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.WordWrap; opacity: 0.75; text: i18n("Install Qt Multimedia for Qt 6 (qt6-multimedia, or qml6-module-qtmultimedia on Debian and Ubuntu), then log in again.") }
        }

        ColumnLayout {
            visible: !root.broken
            anchors.fill: parent
            anchors.margins: Math.max(Kirigami.Units.gridUnit * 0.8, root.conf.radius * 0.6)
            spacing: Kirigami.Units.gridUnit * 0.6

            RowLayout {
                visible: !full.small || root.page === "stations"
                spacing: Kirigami.Units.gridUnit * 0.7
                HoverHandler { id: overPlaying }
                StationLogo {
                    visible: !!root.station
                    name: root.station ? root.station.name : ""
                    source: root.station ? root.station.logo : ""
                    size: Kirigami.Units.gridUnit * 3.6
                }
                ColumnLayout {
                    spacing: 1
                    Layout.fillWidth: true
                    Words {
                        Layout.fillWidth: true
                        text: root.station ? root.station.name : "Radio Planet"
                        font.weight: Font.Bold
                        font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.15
                    }
                    Words {
                        Layout.fillWidth: true
                        text: root.status === "connecting" ? i18n("Connecting…")
                            : root.status === "error" ? i18n("This station isn't answering")
                            : !root.station ? i18n("Choose a station") : root.radio && root.radio.song || root.station.about || ""
                    }
                    Words {
                        visible: text !== ""
                        Layout.fillWidth: true
                        text: root.radio ? root.radio.artist : ""
                        opacity: 0.7
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }
                }
                SoftButton {
                    visible: !!root.station
                    opacity: overPlaying.hovered || activeFocus ? 1 : 0
                    size: Kirigami.Units.gridUnit * 1.6
                    ink: root.ink; accent: root.accent
                    icon: root.favorite ? "star" : "star-outline"
                    tip: root.favorite ? i18n("Remove from favorites") : i18n("Add to favorites")
                    onClicked: root.toggleFavorite(root.station)
                }
                Item {
                    id: donate
                    function open() { Qt.openUrlExternally(root.donateUrl); }
                    implicitWidth: Math.max(heart.width, donateWord.implicitWidth) + 8
                    implicitHeight: heart.height + donateWord.implicitHeight + 8
                    activeFocusOnTab: true
                    Accessible.role: Accessible.Button
                    Accessible.name: i18n("Donate")
                    Accessible.onPressAction: open()
                    Keys.onSpacePressed: open()
                    Keys.onReturnPressed: open()
                    Rectangle {
                        anchors.fill: parent
                        radius: Math.min(root.conf.radius * 0.6, height / 2)
                        color: overDonate.containsMouse || donate.activeFocus ? root.shade(0.1) : "transparent"
                    }
                    Kirigami.Icon {
                        id: heart
                        anchors { top: parent.top; topMargin: 4; horizontalCenter: parent.horizontalCenter }
                        width: Math.round(Kirigami.Units.gridUnit * 1.2); height: width
                        source: Qt.resolvedUrl("../icons/heart.svg")
                        isMask: true
                        color: root.ink
                        scale: overDonate.containsMouse ? 1.15 : 1
                        Behavior on scale { NumberAnimation { duration: Kirigami.Units.shortDuration } }
                    }
                    Words {
                        id: donateWord
                        anchors { top: heart.bottom; horizontalCenter: parent.horizontalCenter }
                        text: i18n("Donate")
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }
                    MouseArea { id: overDonate; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: donate.open() }
                }
            }

            Item {
                visible: !full.small || root.page === "stations"
                Layout.fillWidth: true
                implicitHeight: buttons.implicitHeight
                Loader {
                    anchors.fill: parent
                    active: root.conf.showBars && Kirigami.Units.longDuration > 0   // none when the system's animations are off
                    sourceComponent: Bars {
                        moving: root.status === "playing" && visible
                        volume: root.conf.volume
                        color: root.accent
                    }
                }
                RowLayout {
                    id: buttons
                    anchors.centerIn: parent
                    spacing: Kirigami.Units.gridUnit * 0.5
                    SoftButton { ink: root.ink; accent: root.accent; icon: "previous"; tip: i18n("Previous station"); onClicked: root.skip(-1) }
                    SoftButton {
                        ink: root.ink; accent: root.accent
                        filled: true
                        size: Kirigami.Units.gridUnit * 2.7
                        enabled: !!root.station
                        icon: root.playing ? "stop" : "play"
                        tip: root.playing ? i18n("Stop") : i18n("Play")
                        onClicked: root.toggle()
                    }
                    SoftButton { ink: root.ink; accent: root.accent; icon: "next"; tip: i18n("Next station"); onClicked: root.skip(1) }
                }
            }

            RowLayout {
                visible: root.conf.showVolume && (!full.small || root.page === "stations")
                Layout.fillWidth: true
                Layout.leftMargin: Kirigami.Units.gridUnit
                Layout.rightMargin: Kirigami.Units.gridUnit + Kirigami.Units.iconSizes.small + spacing   // evens out the icon
                spacing: Kirigami.Units.smallSpacing * 2
                Kirigami.Icon {
                    source: Qt.resolvedUrl("../icons/volume.svg")
                    isMask: true
                    color: root.ink
                    opacity: 0.6
                    Layout.preferredWidth: Kirigami.Units.iconSizes.small
                    Layout.preferredHeight: Kirigami.Units.iconSizes.small
                }
                T.Slider {
                    id: volume
                    Layout.fillWidth: true
                    implicitHeight: 18
                    from: 0
                    to: 1
                    stepSize: 0.02
                    Accessible.name: i18n("Volume")
                    onMoved: root.setVolume(value)
                    background: Rectangle {
                        y: (volume.height - height) / 2
                        width: volume.width
                        height: 5
                        radius: 3
                        color: root.shade(0.16)
                        Rectangle { width: handle.x + handle.width / 2; height: parent.height; radius: 3; color: root.accent }
                    }
                    handle: Rectangle {
                        id: handle
                        x: volume.visualPosition * (volume.width - width)
                        y: (volume.height - height) / 2
                        width: 13; height: 13; radius: 7
                        color: root.accent
                        border { width: volume.activeFocus ? 2 : 0; color: root.ink }
                    }
                    Binding on value {
                        when: !volume.pressed
                        value: root.conf.volume
                        restoreMode: Binding.RestoreNone
                    }
                }
            }

            Rectangle {
                visible: full.listed && root.page !== "add" && (root.conf.showSearch || root.page === "countries")
                Layout.fillWidth: true
                implicitHeight: Kirigami.Units.gridUnit * 1.8
                radius: Math.min(height / 2, root.conf.radius)
                color: root.shade(0.09)
                border { width: field.activeFocus ? 1 : 0; color: root.accent }
                Kirigami.Icon {
                    id: glass
                    anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                    width: Kirigami.Units.iconSizes.small; height: width
                    source: Qt.resolvedUrl("../icons/search.svg")
                    isMask: true
                    color: root.ink
                    opacity: 0.6
                }
                TextInput {
                    id: field
                    anchors { left: glass.right; right: clear.left; leftMargin: 8; verticalCenter: parent.verticalCenter }
                    color: root.ink
                    selectionColor: root.accent
                    font: Kirigami.Theme.defaultFont
                    clip: true
                    selectByMouse: true
                    Accessible.name: hint.text
                    onTextChanged: typing.restart()
                    Keys.onEscapePressed: event => { if (text) text = ""; else event.accepted = false; }
                    Words { id: hint; visible: !field.text; text: root.page === "countries" ? i18n("Search countries") : i18n("Search all stations"); opacity: 0.55 }
                    Timer { id: typing; interval: 450; onTriggered: if (root.page === "stations") root.search = field.text.trim() }
                }
                SoftButton {
                    id: clear
                    anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                    visible: field.text !== ""
                    size: Kirigami.Units.gridUnit * 1.3
                    ink: root.ink; accent: root.accent
                    icon: "close"
                    tip: i18n("Clear search")
                    onClicked: field.text = ""
                }
            }

            RowLayout {
                visible: !root.search
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: [["favorites", i18n("My favorites")], ["popular", root.countryName + "  ▾"]]
                    delegate: Rectangle {
                        id: pill
                        required property var modelData
                        readonly property bool country: modelData[0] === "popular"
                        readonly property bool on: root.page === "countries" ? country : root.page === "stations" && root.list === modelData[0]
                        function pick() {
                            // The country's own button, once it's the one showing, opens (and closes) the list of countries.
                            if (country && on) {
                                full.open("countries");
                                return;
                            }
                            field.text = "";
                            root.page = "stations";
                            root.list = modelData[0];
                        }
                        visible: country || !full.small
                        Layout.fillWidth: true
                        Layout.horizontalStretchFactor: 1000   // room goes to the names before the gap
                        Layout.maximumWidth: implicitWidth
                        implicitWidth: Math.ceil(label.implicitWidth) + 25
                        implicitHeight: label.implicitHeight + 8
                        radius: Math.min(height / 2, root.conf.radius)
                        color: on ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.35) : tap.containsMouse ? root.shade(0.08) : "transparent"
                        border { width: activeFocus ? 1 : 0; color: root.accent }
                        activeFocusOnTab: true
                        Accessible.role: Accessible.Button
                        Accessible.name: country ? i18n("Country: %1", root.countryName) : modelData[1]
                        Accessible.onPressAction: pick()
                        Keys.onSpacePressed: pick()
                        Keys.onReturnPressed: pick()
                        Words {
                            id: label
                            anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: Text.AlignHCenter
                            text: pill.modelData[1]
                            font.weight: pill.on ? Font.DemiBold : Font.Normal
                        }
                        MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pill.pick() }
                    }
                }
                Item { Layout.fillWidth: true; Layout.horizontalStretchFactor: 1; Layout.minimumWidth: 0 }
                SoftButton { ink: root.ink; accent: root.accent; chosen: root.page === "add"; icon: "add"; tip: i18n("Add a station"); onClicked: full.open("add") }
            }

            ListView {
                id: view
                onContentYChanged: if (contentY > 0 && contentY + height > contentHeight - 800) root.more()
                visible: full.listed && root.page === "stations"
                Layout.fillWidth: true
                Layout.fillHeight: true
                model: rows
                clip: true
                spacing: 2
                boundsBehavior: Flickable.StopAtBounds
                activeFocusOnTab: true
                Keys.onReturnPressed: if (currentItem) currentItem.play()
                ScrollHandle { list: view; ink: root.ink }
                Connections {
                    target: root
                    property real place: 0
                    function onEmptying() {
                        view.cancelFlick();   // a scroll that's still gliding would go on in the next list
                        place = view.contentY - view.originY;
                    }
                    function onFilled(stay) {
                        view.forceLayout();
                        view.positionViewAtBeginning();
                        if (stay)
                            view.contentY = view.originY + Math.max(0, Math.min(place, view.contentHeight - view.height));
                    }
                }
                delegate: Rectangle {
                    id: row
                    required property int index
                    readonly property var modelData: root.stations[index] || { uuid: "", name: "", logo: "", url: "" }
                    readonly property bool now: !!root.station && modelData.uuid === root.station.uuid && root.playing
                    function play() { root.play(modelData, root.stations); }
                    width: view.width - 12
                    height: Kirigami.Units.gridUnit * 2.5
                    radius: Math.min(root.conf.radius * 0.6, height / 2)
                    color: now ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.28)
                        : overRow.hovered || (view.activeFocus && ListView.isCurrentItem) ? root.shade(0.08) : "transparent"
                    Accessible.role: Accessible.Button
                    Accessible.name: modelData.name
                    Accessible.onPressAction: play()
                    RowLayout {
                        anchors { fill: parent; leftMargin: 6; rightMargin: tools.shown ? tools.width + 8 : 8 }
                        spacing: Kirigami.Units.gridUnit * 0.6
                        StationLogo { name: row.modelData.name; source: row.modelData.logo; size: Kirigami.Units.gridUnit * 1.9 }
                        ColumnLayout {
                            spacing: 0
                            Words { Layout.fillWidth: true; text: row.modelData.name; font.weight: row.now ? Font.DemiBold : Font.Normal }
                            Words { visible: text !== ""; Layout.fillWidth: true; text: row.modelData.about || ""; opacity: 0.65; font.pointSize: Kirigami.Theme.smallFont.pointSize }
                        }
                    }
                    MouseArea { id: over; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.play() }
                    HoverHandler { id: overRow }
                    Row {
                        id: tools
                        readonly property bool shown: overRow.hovered || (view.activeFocus && row.ListView.isCurrentItem)
                        anchors { right: parent.right; rightMargin: 4; verticalCenter: parent.verticalCenter }
                        visible: shown
                        SoftButton {
                            visible: row.modelData.uuid.startsWith("my-") && !root.search
                            size: Kirigami.Units.gridUnit * 1.6
                            ink: root.ink; accent: root.accent
                            icon: "trash"
                            tip: i18n("Remove this station")
                            onClicked: root.removeStation(row.modelData)
                        }
                        SoftButton {
                            readonly property bool liked: root.favorites.some(s => s.uuid === row.modelData.uuid)
                            size: Kirigami.Units.gridUnit * 1.6
                            ink: root.ink; accent: root.accent
                            icon: liked ? "star" : "star-outline"
                            tip: liked ? i18n("Remove from favorites") : i18n("Add to favorites")
                            onClicked: root.toggleFavorite(row.modelData)
                        }
                    }
                }
                PC.BusyIndicator { anchors.centerIn: parent; running: root.loading; visible: running }
                Words {
                    anchors.centerIn: parent
                    width: parent.width - Kirigami.Units.gridUnit * 2
                    visible: !root.loading && root.stations.length === 0
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    opacity: 0.75
                    text: root.failed ? i18n("Couldn't load the stations.")
                        : root.search || root.list === "popular" ? i18n("Nothing found")
                        : i18n("Point at a station and click its star, or add your own with +.")
                }
            }
            ListView {
                id: places
                visible: full.listed && root.page === "countries"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: root.page !== "countries" ? [] : [["world", i18n("Worldwide")]].concat(catalog.countries)
                    .filter(c => c[1].toLowerCase().includes(field.text.trim().toLowerCase()))
                ScrollHandle { list: places; ink: root.ink }
                delegate: Rectangle {
                    id: place
                    required property var modelData
                    readonly property bool now: (root.country || "world") === modelData[0]
                    width: places.width - 12
                    height: Kirigami.Units.gridUnit * 1.9
                    radius: Math.min(root.conf.radius * 0.6, height / 2)
                    color: now ? Qt.rgba(root.accent.r, root.accent.g, root.accent.b, 0.28) : at.containsMouse ? root.shade(0.08) : "transparent"
                    Accessible.role: Accessible.Button
                    Accessible.name: modelData[1]
                    Accessible.onPressAction: full.pickCountry(modelData[0])
                    Words { anchors { left: parent.left; right: parent.right; margins: 12; verticalCenter: parent.verticalCenter } text: place.modelData[1] }
                    MouseArea { id: at; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: full.pickCountry(place.modelData[0]) }
                }
            }

            ColumnLayout {
                id: form
                visible: full.listed && root.page === "add"
                Layout.fillWidth: true
                spacing: Kirigami.Units.gridUnit * 0.5
                readonly property bool valid: /^(https?:\/\/)?[^\s\/]+\.[^\s]+$/i.test(link.text.trim())
                function save() {
                    if (!valid)
                        return;
                    root.addStation(title.text.trim(), link.text.trim());
                    title.text = link.text = "";
                }
                component Box: Rectangle {
                    property alias text: input.text
                    property string label
                    Layout.fillWidth: true
                    implicitHeight: Kirigami.Units.gridUnit * 1.9
                    radius: Math.min(height / 2, root.conf.radius)
                    color: root.shade(0.09)
                    border { width: input.activeFocus ? 1 : 0; color: root.accent }
                    TextInput {
                        id: input
                        anchors { fill: parent; leftMargin: 14; rightMargin: 14 }
                        verticalAlignment: TextInput.AlignVCenter
                        color: root.ink
                        selectionColor: root.accent
                        font: Kirigami.Theme.defaultFont
                        clip: true
                        selectByMouse: true
                        activeFocusOnTab: true
                        Accessible.name: parent.label
                        onAccepted: form.save()
                        Words { anchors.verticalCenter: parent.verticalCenter; visible: !input.text; text: input.parent.label; opacity: 0.55 }
                    }
                }
                Words { text: i18n("Add a station"); font.weight: Font.Bold }
                Box { id: link; label: i18n("Link to the stream (or .m3u, .pls)") }
                Box { id: title; label: i18n("Name") }
                RowLayout {
                    Layout.alignment: Qt.AlignRight
                    SoftButton { ink: root.ink; accent: root.accent; icon: "close"; tip: i18n("Cancel"); onClicked: root.page = "stations" }
                    SoftButton { ink: root.ink; accent: root.accent; filled: true; enabled: form.valid; icon: "check"; tip: i18n("Save and play"); onClicked: form.save() }
                }
            }
            Item { visible: !full.listed || root.page === "add"; Layout.fillHeight: true }
        }
    }
}
