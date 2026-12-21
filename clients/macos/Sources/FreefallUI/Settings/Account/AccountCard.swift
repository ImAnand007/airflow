import Foundation
import FreefallProtocol
import SwiftUI

private enum Words {
    static let inUse = Phrase("In use", "En uso")
    static let change = Phrase("Change account", "Cambiar cuenta")
    static let keyInKeychain = Phrase("Key in the Mac keychain", "Clave en el llavero")
    static let firstLine = Phrase("first line in %@ s", "primera línea en %@ s")
}

private enum Metrics {
    static let padding = EdgeInsets(top: 13, leading: 16, bottom: 13, trailing: 16)
    static let gap: CGFloat = 14
    static let copyGap: CGFloat = 2
    static let border: CGFloat = 1.5
    static let buttonHeight: CGFloat = 34
}

/// The account that plans now, what it is doing and the way to another one.
struct AccountCard: View {
    let guide: Guide
    let account: Account
    let state: ConnectionState?
    let model: String
    let firstLineMilliseconds: Double?
    let change: () -> Void
    @Environment(\.colorScheme) private var scheme

    private var strings: Strings { guide.strings }

    var body: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: SettingsDesign.cardRadius)

        return HStack(spacing: Metrics.gap) {
            VStack(alignment: .leading, spacing: Metrics.copyGap) {
                Text(title).figtree(SettingsDesign.rowTitle, .semibold)
                FlowText(subtitle, size: SettingsDesign.rowHint).foregroundStyle(palette.muted)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            StatusPill(strings(Words.inUse), tone: .accent)
            Button(strings(Words.change), action: change).buttonStyle(SoftButton(height: Metrics.buttonHeight))
        }
        .padding(Metrics.padding).padding(Metrics.border).frame(maxWidth: .infinity, alignment: .leading)
        .background(palette.paper.opacity(SettingsDesign.controlFill), in: shape)
        .overlay(shape.strokeBorder(Design.accent, lineWidth: Metrics.border))
    }

    private var title: String {
        if let vendor = AccountVendor(account) {
            return vendor.title(vendors: guide.vendors, strings: strings)
        }

        return guide.accountTitle(account)
    }

    private var subtitle: String {
        if account == Account.none { return strings.copy(.localHint) }
        if account == Account.auto { return strings.copy(.accountHint) }

        if AccountVendor(account) != nil {
            let parts: [String?] = [model.isEmpty ? nil : model, latencyText]
            return parts.compactMap { $0 }.joined(separator: " · ")
        }

        let parts: [String?] = [stateText, model.isEmpty ? nil : model, latencyText]

        return parts.compactMap { $0 }.joined(separator: " · ")
    }

    private var stateText: String? {
        if account.requiresKey && state == .connected { return strings(Words.keyInKeychain) }

        return strings.connection(state, account: account)
    }

    private var latencyText: String? {
        guard let firstLineMilliseconds else { return nil }

        return String(format: strings(Words.firstLine), Amounts.seconds(firstLineMilliseconds, strings))
    }
}
