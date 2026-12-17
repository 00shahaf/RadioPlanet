import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kcmutils as KCM
import org.kde.kirigami as Kirigami
import org.kde.kquickcontrols as KQuickControls

KCM.SimpleKCM {
    id: page

    property string cfg_look
    property alias cfg_customBackground: background.color
    property alias cfg_customText: ink.color
    property alias cfg_customAccent: accent.color
    property alias cfg_solidity: solidity.value
    property alias cfg_radius: corners.value
    property alias cfg_border: border.checked
    property alias cfg_showList: list.checked
    property alias cfg_showSearch: search.checked
    property alias cfg_showBars: bars.checked
    property alias cfg_showVolume: volume.checked

    Looks { id: ready }

    Kirigami.FormLayout {
        GridLayout {
            Kirigami.FormData.label: i18n("Colors:")
            Kirigami.FormData.labelAlignment: Qt.AlignTop
            columns: 3
            QQC2.ButtonGroup { id: looks }
            Repeater {
                model: ready.order.concat(["system", "custom"])
                delegate: QQC2.RadioButton {
                    required property string modelData
                    readonly property var colors: ready.sets[modelData]
                    QQC2.ButtonGroup.group: looks
                    text: colors ? colors.name : modelData === "system" ? i18n("Follow the system") : i18n("My own")
                    checked: page.cfg_look === modelData
                    onToggled: if (checked) page.cfg_look = modelData
                    Rectangle {
                        visible: !!parent.colors
                        anchors { right: parent.right; rightMargin: -width - 4; verticalCenter: parent.verticalCenter }
                        width: 22; height: 14; radius: 7
                        color: parent.colors ? parent.colors.background : "transparent"
                        border { width: 3; color: parent.colors ? parent.colors.accent : "transparent" }
                    }
                }
            }
            columnSpacing: Kirigami.Units.gridUnit * 2.5
        }
        KQuickControls.ColorButton { id: background; Kirigami.FormData.label: i18n("Background:"); visible: page.cfg_look === "custom"; showAlphaChannel: false }
        KQuickControls.ColorButton { id: ink; Kirigami.FormData.label: i18n("Text:"); visible: page.cfg_look === "custom"; showAlphaChannel: false }
        KQuickControls.ColorButton { id: accent; Kirigami.FormData.label: i18n("Buttons:"); visible: page.cfg_look === "custom"; showAlphaChannel: false }

        Item { Kirigami.FormData.isSection: true }

        RowLayout {
            Kirigami.FormData.label: i18n("Background:")
            QQC2.Label { text: i18n("See-through") }
            QQC2.Slider { id: solidity; from: 0; to: 100; stepSize: 5; Layout.preferredWidth: Kirigami.Units.gridUnit * 12; Accessible.name: i18n("Background strength") }
            QQC2.Label { text: i18n("Solid") }
        }
        RowLayout {
            Kirigami.FormData.label: i18n("Corners:")
            QQC2.Label { text: i18n("Square") }
            QQC2.Slider { id: corners; from: 0; to: 48; stepSize: 2; Layout.preferredWidth: Kirigami.Units.gridUnit * 12; Accessible.name: i18n("Corner roundness") }
            QQC2.Label { text: i18n("Round") }
        }
        QQC2.CheckBox { id: border; text: i18n("Thin outline") }

        Item { Kirigami.FormData.isSection: true }

        QQC2.CheckBox { id: list; Kirigami.FormData.label: i18n("Show:"); text: i18n("Station list") }
        QQC2.CheckBox { id: search; text: i18n("Search"); enabled: list.checked }
        QQC2.CheckBox { id: bars; text: i18n("Bars that move with the sound") }
        QQC2.CheckBox { id: volume; text: i18n("Volume") }
    }
}
