import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

/* A station's logo on a rounded white tile, or its first letter when there's none. */
Item {
    id: logo
    property string name
    property real size
    property real corner: size * 0.24
    property string source
    // Loaded no larger than it's shown.
    readonly property int pixels: Math.ceil(size * Math.max(1, Screen.devicePixelRatio) / 16) * 16

    Layout.preferredWidth: size
    Layout.preferredHeight: size

    Rectangle {
        anchors.fill: parent
        radius: logo.corner
        color: "white"
        Text {
            anchors.centerIn: parent
            visible: picture.status !== Image.Ready
            text: logo.name.trim().charAt(0).toUpperCase()
            color: "#5a6580"
            font { bold: true; pixelSize: Math.max(8, logo.size / 2.2) }
        }
    }
    Kirigami.ShadowedImage {
        id: picture
        anchors.fill: parent
        radius: logo.corner
        color: "transparent"
        visible: status === Image.Ready
        source: logo.source
        fillMode: Image.PreserveAspectFit
        sourceSize: Qt.size(logo.pixels, logo.pixels)
        asynchronous: true
    }
}
