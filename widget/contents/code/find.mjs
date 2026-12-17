/* Looks through the built-in station files. It runs beside the widget (as a WorkerScript), so Plasma never waits for it. */
let lists = [];

/* Every station file calls this with its own stations, and "all" with everyone's. */
export function serve(given) {
    lists = given;
    WorkerScript.onMessage = answer;
}

function fold(text) {
    return text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");
}

/*
 * Where in list.rows the stations with these words in their name begin, as [popularity, list, position].
 * It goes through the long texts in place: cutting them into lines first would take many times the memory.
 */
function look(list, words, visit) {
    const names = list.names, rows = list.rows;
    let name = 0, row = 0;   // where the current line begins in each
    for (let at = names.indexOf(words); at >= 0; at = names.indexOf(words, name)) {
        for (let end = names.indexOf("\n", name); end >= 0 && end < at; end = names.indexOf("\n", name)) {
            name = end + 1;
            row = rows.indexOf("\n", row) + 1;
        }
        visit(row);
        const end = names.indexOf("\n", name);
        if (end < 0)
            return;
        name = end + 1;
        row = rows.indexOf("\n", row) + 1;
    }
}

function station(list, at) {
    const end = list.rows.indexOf("\n", at);
    const [, code, name, url, logo, about, its] = list.rows.slice(at, end < 0 ? undefined : end).split("\t");
    return { code: code, cc: its || list.cc, name: name, url: url, logo: logo, about: about };
}

/* [words]: "" is everything; [without]: a country to leave out; [from], [count]: which part. Most listened first. */
function answer({ turn, words, without, from, count }) {
    const wanted = fold(words).trim(), enough = from + count + 1;
    let found = [];
    const first = (a, b) => a.place - b.place;
    for (const list of lists) {
        if (!list.rows || (without && list.cc === without))
            continue;
        let here = 0;
        look(list, wanted, at => {
            // Within a country they're in order already, so no more than this many can make it.
            if (here++ < enough)
                found.push({ place: parseInt(list.rows.substr(at, 8)), list: list, at: at });
        });
        if (found.length > enough * 4)
            found = found.sort(first).slice(0, enough);
    }
    found.sort(first);
    WorkerScript.sendMessage({ turn: turn, stations: found.slice(from, from + count).map(f => station(f.list, f.at)), more: found.length > from + count });
}
