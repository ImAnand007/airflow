import AirflowCore
import AirflowProtocol
import SwiftUI

/// The panel at rest: the mode, the last command and the settings of every day.
struct PanelResting: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelModeControl(guide: guide)
            if let transcript = guide.status.transcript {
                PanelLastCommand(guide: guide, transcript: transcript)
            }
            if let error = guide.status.error, error.needsModel {
                PanelNeedsModel(message: strings.coreMessage(error), strings: strings, open: guide.openProviders)
            }
            if let settings = guide.status.settings {
                rows(settings)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private func rows(_ settings: AirflowProtocol.Settings) -> some View {
        PanelSettingsRow(title: strings.text(.language), value: strings.name(settings.language)) {
            open(.general)
        }
        PanelSettingsRow(title: strings.text(.planner), value: guide.plannerTitle) {
            open(.account)
        }
        PanelSettingsRow(title: strings.text(.key), value: strings.name(settings.holdKey)) {
            open(.general)
        }
        PanelSwitchRow(title: strings.copy(.background), on: settings.background) {
            select(\.background, !settings.background)
        }.disabled(guide.isCoreLost)
        PanelSwitchRow(title: strings.copy(.speakReplies), on: settings.speakReplies) {
            select(\.speakReplies, !settings.speakReplies)
        }.disabled(guide.isCoreLost)
    }

    private func open(_ page: SettingsPage) {
        guide.page = page
        guide.showSettings?()
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
    }
}

/// The way out of a request that needed a model with none connected.
private struct PanelNeedsModel: View {
    let message: String
    let strings: Strings
    let open: () -> Void

    var body: some View {
        PanelCard {
            FlowText(message, size: PanelDesign.warningSize, lineHeight: PanelDesign.warningLineHeight)
                .frame(maxWidth: .infinity, alignment: .leading)
            Button(strings.openProviders, action: open).buttonStyle(SoftButton(height: PanelDesign.rowButton))
        }
    }
}

/// The card with the last request, how long it took and the repeat control.
struct PanelLastCommand: View {
    let guide: Guide
    let transcript: Transcript
    private var strings: Strings { guide.strings }

    var body: some View {
        PanelCard {
            PanelCaption(strings.copy(.last))
            PanelQuote("«\(transcript.displayText)»")
            HStack(spacing: PanelDesign.actionGap) {
                PanelCaption(PanelLines(guide: guide).timing)
                Spacer(minLength: 0)
                if canRepeat {
                    Button(strings.copy(.repeatOrder), action: guide.repeatLast)
                        .buttonStyle(SoftButton(height: PanelDesign.smallButton))
                }
            }
        }
    }

    private var canRepeat: Bool {
        guide.status.isReady && !guide.visible && transcript.canRepeat
    }
}
