import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC

/* A round button. "filled" is the main one. */
Item {
    id: button

    property string icon   // one of the widget's own, in contents/icons
    property string tip
    property bool filled: false
    property bool chosen: false   // switched on
    property real size: Kirigami.Units.gridUnit * 1.9
    property color ink
    property color accent
    signal clicked

    implicitWidth: size
    implicitHeight: size
    opacity: enabled ? 1 : 0.4
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: tip
    Accessible.onPressAction: clicked()
    Keys.onSpacePressed: clicked()
    Keys.onReturnPressed: clicked()

    Rectangle {
        anchors.fill: parent
        radius: width / 2
        color: button.filled || button.chosen ? button.accent : button.ink
        opacity: button.chosen ? 0.35 : button.filled ? (mouse.containsMouse ? 0.85 : 1) : mouse.pressed ? 0.22 : mouse.containsMouse || button.activeFocus ? 0.13 : 0
        Behavior on opacity { NumberAnimation { duration: 120 } }
    }
    Kirigami.Icon {
        anchors.centerIn: parent
        width: Math.round(button.size * (button.filled ? 0.46 : 0.5))
        height: width
        source: Qt.resolvedUrl("../icons/" + button.icon + ".svg")
        isMask: true
        color: button.filled ? (Kirigami.ColorUtils.brightnessForColor(button.accent) === Kirigami.ColorUtils.Light ? "#1d2230" : "#ffffff") : button.ink
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: button.clicked()
    }
    PC.ToolTip {
        visible: mouse.containsMouse && text !== ""
        text: button.tip
    }
}
