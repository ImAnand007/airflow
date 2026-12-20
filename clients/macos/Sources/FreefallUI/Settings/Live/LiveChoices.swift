import FreefallProtocol
import SwiftUI

/// The vendor of the live conversation, as three cards that save the setting.
struct LiveChoices: View {
    let guide: Guide
    private var strings: Strings { guide.strings }
    private var current: Conversation { guide.status.settings?.conversation ?? .off }

    var body: some View {
        SettingsSection(strings(Text.heading)) {
            LazyVGrid(columns: columns, spacing: Metrics.cardGap) {
                ForEach(LiveVendor.allCases) { vendor in
                    card(vendor)
                }
            }
        }
    }

    private var columns: [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: Metrics.cardGap), count: LiveVendor.allCases.count)
    }

    private func card(_ vendor: LiveVendor) -> some View {
        ChoiceCard(title: strings(vendor.title), hint: hint(vendor),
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
