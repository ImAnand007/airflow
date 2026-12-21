import FreefallProtocol
import SwiftUI

/// The three groups of the providers page: subscriptions, API keys and local servers.
struct ProvidersContent: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @State private var connections = AccountConnections(validatesOnSave: true)
    @State private var states: [String: ConnectionState] = [:]
    @State private var presentation: Presentation?

    private var strings: Strings { guide.strings }
    private var subscriptionAccounts: [Account] { [.claude, .chatgpt] }
    private var remoteVendors: [Vendor] { guide.vendors.filter { !$0.local && $0.keyEnv != nil } }
    private var localVendors: [Vendor] { guide.vendors.filter(\.local) }

    var body: some View {
        VStack(alignment: .leading, spacing: Metrics.groupGap) {
            subscriptionGroup
            keysGroup
            localGroup
            footer
        }
        .task { load() }
        .sheet(item: $presentation) { item in
            switch item {
            case .connection(let account): connectionSheet(account)
            case .key(let vendor): ProviderKeySheet(guide: guide, vendor: vendor) { presentation = nil }
            }
        }
    }

    private var subscriptionGroup: some View {
        SettingsSection(strings.intelligence(.session)) {
            LazyVGrid(columns: grid(Metrics.subscriptionColumns), spacing: Metrics.gridGap) {
                ForEach(subscriptionAccounts, id: \.self) { account in
                    ProviderTile(strings: strings, name: subscriptionTitle(account),
                                 state: subscriptionState(account),
                                 action: { presentation = .connection(account) })
                }
            }
        }
    }

    private var keysGroup: some View {
        SettingsSection(strings(Wording.apiKeys)) {
            LazyVGrid(columns: grid(Metrics.keyColumns), spacing: Metrics.gridGap) {
                ForEach(remoteVendors) { vendor in
                    ProviderTile(strings: strings, name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor), action: { open(vendor) })
                }
            }
        }
    }

    private var localGroup: some View {
        SettingsSection(strings(Wording.localServers)) {
            LazyVGrid(columns: grid(Metrics.localColumns), spacing: Metrics.gridGap) {
                ForEach(localVendors) { vendor in
                    ProviderTile(strings: strings, name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor))
                }
            }
        }
    }

    private var footer: some View {
        FlowText(strings(Wording.footer), size: Metrics.footerSize)
            .foregroundStyle(Palette(scheme).muted)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func grid(_ count: Int) -> [GridItem] {
        Array(repeating: GridItem(.flexible(), spacing: Metrics.gridGap), count: count)
    }

    private func subscriptionTitle(_ account: Account) -> String {
        account == .claude ? strings.copy(.claude) : strings.copy(.chatGPT)
    }

    private func subscriptionState(_ account: Account) -> ProviderState {
        if isSelected(account) { return .inUse }
        return isConnected(connectionState(account)) ? .connected : .signIn
    }

    private func connectionState(_ account: Account) -> ConnectionState? {
        if hasSample { return ProviderSamples.connections[account.rawValue] }
        return states[account.rawValue]
    }

    private func state(of vendor: Vendor) -> ProviderState {
        if isSelected(ProviderDirectory.account(of: vendor)) { return .inUse }
        if vendor.local { return vendor.usable ? .detected : .notOpen }
        if ProviderDirectory.isCompatible(vendor) && !vendor.usable { return .configure }
        return vendor.usable ? .keyStored : .noKey
    }

    private func open(_ vendor: Vendor) {
        let account = ProviderDirectory.account(of: vendor)
        presentation = account.requiresKey ? .connection(account) : .key(vendor)
    }

    private func connectionSheet(_ account: Account) -> some View {
        ConnectionSheet(strings: strings, account: account, connections: connections,
                        state: states[account.rawValue] ?? connections.summary(account.rawValue),
                        cancel: {
            states[account.rawValue] = connections.summary(account.rawValue)
            presentation = nil
        }, complete: { state, use in
            states[account.rawValue] = state
            if use { select(account) } else if isSelected(account) { deselect() }
            presentation = nil
        })
    }

    private func select(_ account: Account) {
        var changes = Changes(\.account, account)
        changes.cloud = .auto
        Task { await guide.select(changes) }
    }

    private func deselect() {
        var changes = Changes(\.account, Account.none)
        changes.cloud = .off
        Task { await guide.select(changes) }
    }

    private func load() {
        guard !hasSample else { return }
        for account in Account.subscriptions {
            states[account.rawValue] = connections.summary(account.rawValue)
        }
    }

    private var hasSample: Bool { !ProviderSamples.connections.isEmpty }

    private func isConnected(_ state: ConnectionState?) -> Bool {
        state == .connected || state == .quota
    }

    private func isSelected(_ account: Account) -> Bool {
        ProviderDirectory.accountName(of: guide.selectedPlanner.rawValue)
            == ProviderDirectory.accountName(of: account.rawValue)
    }
}

private enum Presentation: Identifiable {
    case connection(Account)
    case key(Vendor)

    var id: String {
        switch self {
        case .connection(let account): "connection:\(account.rawValue)"
        case .key(let vendor): "key:\(vendor.name)"
        }
    }
}

private enum Wording {
    static let apiKeys = Phrase("API keys", "Claves de API")
    static let localServers = Phrase("Run on this Mac, no key", "Corren en esta Mac, sin clave")
    static let footer = Phrase("Tap a provider to paste its key. It stays in the Mac Keychain, never in a file.",
                               "Tocá un proveedor para pegar su clave. Queda en el llavero de la Mac y nunca en un archivo.")
}

private enum Metrics {
    static let groupGap: CGFloat = SettingsDesign.pageGap
    static let gridGap: CGFloat = 8
    static let subscriptionColumns = 2
    static let keyColumns = 3
    static let localColumns = 2
    static let footerSize: CGFloat = 12.5
}
