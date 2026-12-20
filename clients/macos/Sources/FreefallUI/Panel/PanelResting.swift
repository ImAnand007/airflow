import FreefallCore
import FreefallProtocol
import SwiftUI

/// The panel at rest: the mode, the last command and the settings of every day.
struct PanelResting: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelModeControl(guide: guide)
            if let transcript = guide.status.transcript {
                PanelLastCommand(guide: guide, transcript: transcript)
            }
            if let settings = guide.status.settings {
                rows(settings)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder private func rows(_ settings: FreefallProtocol.Settings) -> some View {
        PanelSettingsRow(title: strings.text(.language), value: strings.name(settings.language)) {
            open(.general)
        }
        PanelSettingsRow(title: strings.text(.planner), value: guide.accountTitle(guide.selectedPlanner)) {
            open(.account)
        }
        PanelSettingsRow(title: strings.text(.key), value: strings.name(settings.holdKey)) {
            open(.general)
        }
        PanelSwitchRow(title: strings.copy(.background), on: settings.background) {
            select(\.background, !settings.background)
        }
        PanelSwitchRow(title: strings.copy(.speakReplies), on: settings.speakReplies) {
            select(\.speakReplies, !settings.speakReplies)
        }
    }

    private func open(_ page: SettingsPage) {
        guide.page = page
        guide.showSettings?()
    }

    private func select(_ field: WritableKeyPath<Changes, Bool?>, _ value: Bool) {
        Task { await guide.select(Changes(field, value)) }
    }
}

/// The card with the last request, how long it took and the repeat control.
struct PanelLastCommand: View {
    let guide: Guide
    let transcript: Transcript
    @Environment(\.colorScheme) private var scheme
    private var strings: Strings { guide.strings }

    var body: some View {
        PanelCard {
            caption(strings.copy(.last))
            Text(verbatim: "«\(transcript.displayText)»").figtree(PanelDesign.quoteSize, .medium)
                .lineHeight(PanelDesign.quoteLineHeight, size: PanelDesign.quoteSize)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: PanelDesign.actionGap) {
                caption(PanelLines(guide: guide).timing)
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

    private func caption(_ text: String) -> some View {
        Text(verbatim: text).figtree(PanelDesign.labelSize)
            .lineHeight(PanelDesign.labelLineHeight, size: PanelDesign.labelSize)
            .foregroundStyle(Palette(scheme).muted)
    }
}
