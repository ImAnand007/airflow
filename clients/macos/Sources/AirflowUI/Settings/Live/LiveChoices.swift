import AirflowProtocol
import SwiftUI

/// The vendor of the live conversation, as three cards that save the setting.
struct LiveChoices: View {
    let guide: Guide
    @State private var missingKey: Conversation?
    private var strings: Strings { guide.strings }
    private var current: Conversation { guide.status.settings?.conversation ?? .off }
    private var model: LiveStatusModel { LiveStatusModel(guide.status, strings: strings) }

    var body: some View {
        SettingsSection(strings(Text.heading)) {
            VStack(alignment: .leading, spacing: Metrics.cardGap) {
                Grid(horizontalSpacing: Metrics.cardGap) {
                    GridRow {
                        ForEach(LiveVendor.allCases) { vendor in
                            card(vendor)
                        }
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
                notices
            }
        }
    }

    @ViewBuilder private var notices: some View {
        serviceNotice
        failureNotice
        missingKeyNotice
    }

    @ViewBuilder private var serviceNotice: some View {
        if let notice = model.serviceNotice {
            LiveServiceNotice(text: notice, turnOn: strings.liveTurnAirflowOnTitle,
                              action: guide.status.isReady ? { guide.toggle() } : nil)
        }
    }

    @ViewBuilder private var failureNotice: some View {
        if let reason = model.failureReason {
            LiveFailureNotice(reason: reason, retryTitle: strings.text(.retry),
                              providersTitle: strings.liveOpenProvidersTitle,
                              offersProviders: model.failureOffersProviders, canRetry: !guide.isCoreLost,
                              retry: { Task { await retryLiveConversation(guide) } },
                              openProviders: { guide.page = .providers })
        }
    }

    @ViewBuilder private var missingKeyNotice: some View {
        if showsMissingKey, let missingKey {
            LiveMissingKeyNotice(reason: strings.liveMissingKeyReason(for: missingKey),
                                 providersTitle: strings.liveOpenProvidersTitle,
                                 openProviders: { guide.page = .providers })
        }
    }

    private var showsMissingKey: Bool {
        guard let missingKey, case .missingKey = liveChoiceDecision(for: missingKey, vendors: guide.vendors) else {
            return false
        }

        return true
    }

    private func card(_ vendor: LiveVendor) -> some View {
        LiveCard(title: strings(vendor.title), hint: hint(vendor),
                 selected: vendor.conversation == current) {
            Task {
                let decision = await chooseLiveConversation(guide, vendor.conversation)
                switch decision {
                case .missingKey(let conversation): missingKey = conversation
                case .select: missingKey = nil
                }
            }
        }.disabled(guide.isCoreLost)
    }

    private func hint(_ vendor: LiveVendor) -> String {
        guard let model = vendor.liveModel, hasKey(vendor) else { return strings(vendor.hint) }

        return strings(Text.liveModel(model))
    }

    private func hasKey(_ vendor: LiveVendor) -> Bool {
        guard let name = vendor.vendor else { return false }

        return guide.vendors.contains { $0.name == name && $0.usable }
    }
}

/// One card of the vendor row. All cards stretch to the tallest and center their copy.
private struct LiveCard: View {
    let title: String
    let hint: String
    let selected: Bool
    let action: () -> Void
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.choiceRadius)
        let border = selected ? Design.accent : palette.shade.opacity(SettingsDesign.choiceIdle)

        return Button(action: action) {
            VStack(alignment: .leading, spacing: SettingsDesign.choiceHintTop) {
                SwiftUI.Text(title).figtree(SettingsDesign.rowTitle, .semibold)
                FlowText(hint, size: SettingsDesign.rowHint, lineHeight: SettingsDesign.rowHintLineHeight)
                    .foregroundStyle(palette.muted)
            }
            .multilineTextAlignment(.leading)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .padding(SettingsDesign.choicePadding)
            .padding(SettingsDesign.choiceBorder)
            .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
            .overlay(shape.strokeBorder(border, lineWidth: SettingsDesign.choiceBorder))
            .contentShape(shape)
        }
        .buttonStyle(.plain).accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// One card of the vendor grid: the choice it saves and the copy it shows.
private enum LiveVendor: String, CaseIterable, Identifiable {
    case off, gemini, openai

    var id: String { rawValue }

    /// The setting the card selects.
    var conversation: Conversation { Conversation(rawValue: rawValue) ?? .off }

    /// The vendor whose stored key the card needs, nil when it needs none.
    var vendor: String? { self == .off ? nil : rawValue }

    /// The model the vendor's live conversation runs on.
    var liveModel: String? {
        switch self {
        case .off: nil
        case .gemini: "gemini-live-1"
        case .openai: "gpt-realtime"
        }
    }

    var title: Phrase {
        switch self {
        case .off: Phrase("Off", "Apagada")
        case .gemini: Phrase("Gemini Live", "Gemini Live")
        case .openai: Phrase("OpenAI Realtime", "OpenAI Realtime")
        }
    }

    /// The hint shown while the card's key is missing.
    var hint: Phrase {
        switch self {
        case .off: Phrase("Hold the key, say the request and let go.",
                          "Mantenés la tecla, decís el pedido y soltás.")
        case .gemini: Phrase("The Google Gemini key is missing.", "Falta la clave de Google Gemini.")
        case .openai: Phrase("The OpenAI key is missing.", "Falta la clave de OpenAI.")
        }
    }
}

private enum Text {
    static let heading = Phrase("With whom", "Con quién")

    static func liveModel(_ model: String) -> Phrase {
        Phrase("Live model: \(model)", "Modelo en vivo: \(model)")
    }
}

private enum Metrics {
    static let cardGap: CGFloat = 10
}
