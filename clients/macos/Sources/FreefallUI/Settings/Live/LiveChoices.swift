import FreefallProtocol
import SwiftUI

/// The vendor of the live conversation, as three cards that save the setting.
struct LiveChoices: View {
    let guide: Guide
    private var strings: Strings { guide.strings }
    private var current: Conversation { guide.status.settings?.conversation ?? .off }

    var body: some View {
        SettingsSection(strings(Text.heading)) {
            Grid(horizontalSpacing: Metrics.cardGap) {
                GridRow {
                    ForEach(LiveVendor.allCases) { vendor in
                        card(vendor)
                    }
                }
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func card(_ vendor: LiveVendor) -> some View {
        LiveCard(title: strings(vendor.title), hint: hint(vendor),
                 selected: vendor.conversation == current) {
            Task { await guide.select(Changes(\.conversation, vendor.conversation)) }
        }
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
                SwiftUI.Text(hint).figtree(SettingsDesign.rowHint)
                    .lineHeight(SettingsDesign.rowHintLineHeight, size: SettingsDesign.rowHint)
                    .foregroundStyle(palette.muted).fixedSize(horizontal: false, vertical: true)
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
