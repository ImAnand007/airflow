import FreefallProtocol
import SwiftUI

/// The panel with a notice from the core: what it cannot do and the click that fixes it.
struct PanelWarning: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            if let warning = guide.warning {
                PanelWarningCard(guide: guide, warning: warning)
            }
            PanelModeControl(guide: guide)
            if let settings = guide.status.settings {
                PanelSettingsRow(title: strings.text(.planner), value: guide.plannerTitle) {
                    guide.page = .account
                    guide.showSettings?()
                }
                PanelSwitchRow(title: strings.copy(.background), on: settings.background) {
                    Task { await guide.select(Changes(\.background, !settings.background)) }
                }
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// The amber card of a core notice, with the pane that fixes it and the dismiss control.
struct PanelWarningCard: View {
    let guide: Guide
    let warning: String
    private var strings: Strings { guide.strings }

    private enum Words {
        static let open = Phrase("Open Screen Recording", "Abrir Grabación de pantalla")
    }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.warningGap) {
            HStack(alignment: .top, spacing: PanelDesign.warningGap) {
                IconView(.warning, size: PanelDesign.warningIcon, weight: PanelDesign.warningIconWeight,
                         color: PanelDesign.caution)
                Text(verbatim: warning).figtree(PanelDesign.warningSize, .medium)
                    .panelLineHeight(PanelDesign.warningLineHeight, size: PanelDesign.warningSize)
                    .fixedSize(horizontal: false, vertical: true)
            }.foregroundStyle(PanelDesign.caution)
            buttons
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(PanelDesign.cardPadding)
        .background(PanelDesign.amber.opacity(PanelDesign.warningFill),
                    in: RoundedRectangle(cornerRadius: PanelDesign.cardRadius))
    }

    /// The two ways out of the notice: the design lets them run past the card's own width.
    private var buttons: some View {
        Color.clear.frame(height: PanelDesign.rowButton)
            .overlay(alignment: .leading) {
                HStack(spacing: PanelDesign.buttonGap) {
                    if strings.warningNeedsScreenRecording(warning) {
                        Button(strings(Words.open), action: guide.openScreenRecordingSettings)
                            .buttonStyle(SoftButton(height: PanelDesign.rowButton))
                    }
                    Button(strings.copy(.dismiss), action: guide.dismissWarning)
                        .buttonStyle(SoftButton(height: PanelDesign.rowButton))
                }.fixedSize(horizontal: true, vertical: false)
            }
    }
}

extension Strings {
    /// Whether a core notice is about seeing the screen, so it can offer the pane that allows it.
    func warningNeedsScreenRecording(_ warning: String) -> Bool {
        warning.localizedCaseInsensitiveContains(text(.recording))
            || warning.localizedCaseInsensitiveContains(screenWord)
    }

    private var screenWord: String {
        spanish ? "pantalla" : "screen"
    }
}
