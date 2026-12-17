import QtQuick

/* The ready-made color sets. "system" and "custom" are worked out by the widget. */
QtObject {
    readonly property var sets: ({
        night: { name: i18n("Night"), background: "#252b3b", text: "#eceff8", accent: "#9db8f5" },
        lavender: { name: i18n("Lavender"), background: "#322d47", text: "#f0edfa", accent: "#bfaef2" },
        forest: { name: i18n("Forest"), background: "#24332f", text: "#e8f2ed", accent: "#8fcbb0" },
        cloud: { name: i18n("Cloud"), background: "#f4f6fb", text: "#2f3648", accent: "#6f90e6" },
        sand: { name: i18n("Sand"), background: "#f5ecdc", text: "#4a3c2a", accent: "#d09a5b" },
        rose: { name: i18n("Rose"), background: "#f8eaed", text: "#4c343b", accent: "#d58a9d" },
        mint: { name: i18n("Mint"), background: "#e7f3ed", text: "#28433b", accent: "#62ac92" }
    })
    readonly property var order: ["night", "lavender", "forest", "cloud", "sand", "rose", "mint"]
}
