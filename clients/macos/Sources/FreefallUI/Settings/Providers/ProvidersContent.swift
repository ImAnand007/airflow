import FreefallProtocol
import SwiftUI

/// The three groups of the providers page: subscriptions, API keys and local servers.
struct ProvidersContent: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @State private var connections = AccountConnections(validatesOnSave: true)
    @State private var states: [String: ConnectionState] = [:]
    @State private var presentation: Presentation?
    @State private var pendingDisconnect: Account?
    @State private var failure: ProviderDisconnectFailure?
    private let modelMemory = ProviderModelMemory()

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
            if let failure { SettingsNotice(failure.text(strings)) }
        }
        .task { load() }
        .onChange(of: guide.vendors) { _, _ in accountsChanged() }
        .sheet(item: $presentation) { item in
            switch item {
            case .connection(let account): connectionSheet(account)
            case .key(let vendor):
                ProviderKeySheet(guide: guide, vendor: vendor, onSent: { keySent(vendor) },
                                 dismiss: { presentation = nil })
            case .models(let vendor):
                LocalModelSheet(guide: guide, vendor: vendor,
                                select: { account in select(account) },
                                dismiss: { presentation = nil })
            }
        }
        .confirmationDialog(strings.intelligence(.disconnect), isPresented: isConfirmingDisconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { confirmDisconnect() }
        }
    }

    private var subscriptionGroup: some View {
        SettingsSection(strings.intelligence(.session)) {
            LazyVGrid(columns: grid(Metrics.subscriptionColumns), spacing: Metrics.gridGap) {
                ForEach(subscriptionAccounts, id: \.self) { account in
                    ProviderTile(strings: strings, account: account, name: subscriptionTitle(account),
                                 state: subscriptionState(account),
                                 action: { click(account) })
                        .contextMenu { subscriptionMenu(account) }
                }
            }
        }
    }

    private var keysGroup: some View {
        SettingsSection(strings(Wording.apiKeys)) {
            LazyVGrid(columns: grid(Metrics.keyColumns), spacing: Metrics.gridGap) {
                ForEach(remoteVendors) { vendor in
                    ProviderTile(strings: strings, account: ProviderDirectory.account(of: vendor),
                                 name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor), action: { click(vendor) })
                        .contextMenu { vendorMenu(vendor) }
                }
            }
        }
    }

    private var localGroup: some View {
        SettingsSection(strings(Wording.localServers)) {
            LazyVGrid(columns: grid(Metrics.localColumns), spacing: Metrics.gridGap) {
                ForEach(localVendors) { vendor in
                    ProviderTile(strings: strings, account: ProviderDirectory.account(of: vendor),
                                 name: ProviderDirectory.name(of: vendor, strings: strings),
                                 state: state(of: vendor), action: { click(vendor) })
                        .contextMenu { vendorMenu(vendor) }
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
        ProviderDecision.subscriptionState(account, connection: connectionState(account),
                                           selectedPlanner: guide.selectedPlanner)
    }

    private func connectionState(_ account: Account) -> ConnectionState? {
        if hasSample { return ProviderSamples.connections[account.rawValue] }
        return states[account.rawValue]
    }

    private func state(of vendor: Vendor) -> ProviderState {
        ProviderDecision.vendorState(vendor, isUsable: vendor.usable,
                                     selectedPlanner: guide.selectedPlanner)
    }

    private func click(_ account: Account) {
        perform(ProviderDecision.subscriptionRoute(account, connection: connectionState(account),
                                                   selectedPlanner: guide.selectedPlanner))
    }

    private func click(_ vendor: Vendor) {
        perform(ProviderDecision.vendorRoute(vendor, isUsable: vendor.usable,
                                             selectedPlanner: guide.selectedPlanner,
                                             rememberedModel: modelMemory.modelID(for: vendor)))
    }

    private func perform(_ action: ProviderAction) {
        failure = nil
        switch action {
        case .activate(let account): select(account)
        case .connection(let account): presentation = .connection(account)
        case .key(let vendor): presentation = .key(vendor)
        case .models(let vendor): presentation = .models(vendor)
        }
    }

    @ViewBuilder private func subscriptionMenu(_ account: Account) -> some View {
        if ProviderDecision.subscriptionMenu(connection: connectionState(account)).contains(.disconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { pendingDisconnect = account }
        }
    }

    @ViewBuilder private func vendorMenu(_ vendor: Vendor) -> some View {
        let actions = ProviderDecision.vendorMenu(vendor, isUsable: vendor.usable)
        let account = ProviderDirectory.account(of: vendor)

        if actions.contains(.chooseModel) {
            Button(ProviderState.chooseModel.text(strings)) {
                presentation = .models(vendor)
            }
        }
        if actions.contains(.replaceKey) {
            Button(strings.intelligence(vendor.usable ? .replace : .connect)) {
                perform(ProviderDecision.managementRoute(vendor, account: account))
            }
        }
        if actions.contains(.disconnect) {
            Button(strings.intelligence(.disconnect), role: .destructive) { pendingDisconnect = account }
        }
    }

    private func connectionSheet(_ account: Account) -> some View {
        ConnectionSheet(strings: strings, account: account, connections: connections,
                        state: states[account.rawValue] ?? connections.summary(account.rawValue),
                        cancel: {
            let summary = connections.summary(account.rawValue)
            states[account.rawValue] = summary
            presentation = nil
        }, complete: { state, use in
            states[account.rawValue] = state
            updateKeyUsability(account, state: state)
            if use { select(account) } else if isSelected(account) { deselect() }
            presentation = nil
        })
    }

    private func keySent(_ vendor: Vendor) {
        let account = ProviderDirectory.account(of: vendor)
        guide.clearVendorUsability(for: account)
        load()
    }

    private func updateKeyUsability(_ account: Account, state: ConnectionState) {
        guard account.requiresKey else { return }

        let isStored = ProviderDecision.isConnected(state) || state == .unverified
        guide.setVendorUsability(isStored, for: account)
    }

    private var isConfirmingDisconnect: Binding<Bool> {
        Binding(get: { pendingDisconnect != nil }, set: { if !$0 { pendingDisconnect = nil } })
    }

    private func confirmDisconnect() {
        guard let account = pendingDisconnect else { return }
        pendingDisconnect = nil
        disconnect(account)
    }

    private func disconnect(_ account: Account) {
        failure = nil
        Task {
            do {
                try await connections.disconnect(account.rawValue)
            } catch {
                failure = ProviderDisconnectFailure(error)
                return
            }
            states[account.rawValue] = connections.summary(account.rawValue)
            guide.setVendorUsability(false, for: account)
            if isSelected(account) { deselect() }
        }
    }

    private func select(_ account: Account) {
        modelMemory.remember(account)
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
        for account in Account.subscriptions + Account.gateways {
            states[account.rawValue] = connections.summary(account.rawValue)
        }
    }

    private func accountsChanged() {
        load()
    }

    private var hasSample: Bool { !ProviderSamples.connections.isEmpty }

    private func isSelected(_ account: Account) -> Bool {
        ProviderDecision.isActive(account, selectedPlanner: guide.selectedPlanner)
    }
}

enum ProviderDisconnectFailure: Equatable {
    case keychain, failed

    init(_ error: Error) {
        let isKeychain = (error as? ConnectionError) == .keychainFailure
        self = isKeychain ? .keychain : .failed
    }

    /// The localized notice shown when a disconnect fails.
    func text(_ strings: Strings) -> String {
        switch self {
        case .keychain:
            strings(Phrase("Couldn’t remove this key from Keychain. Try again.",
                           "No se pudo quitar esta clave del llavero. Volvé a intentar."))
        case .failed:
            strings(Phrase("Couldn’t disconnect from the provider. Try again.",
                           "No se pudo desconectar del proveedor. Volvé a intentar."))
        }
    }
}

private enum Presentation: Identifiable {
    case connection(Account)
    case key(Vendor)
    case models(Vendor)

    var id: String {
        switch self {
        case .connection(let account): "connection:\(account.rawValue)"
        case .key(let vendor): "key:\(vendor.name)"
        case .models(let vendor): "models:\(vendor.name)"
        }
    }
}

private enum Wording {
    static let apiKeys = Phrase("API keys", "Claves de API")
    static let localServers = Phrase("Run on this Mac, no key", "Corren en esta Mac, sin clave")
    static let footer = Phrase(
        "Tap a provider to use it or set it up. Right-click to manage its key or model. "
            + "Keys stay in the Mac Keychain.",
        "Tocá un proveedor para usarlo o configurarlo. Con clic derecho gestionás su clave o modelo. "
            + "Las claves quedan en el llavero de la Mac."
    )
}

private enum Metrics {
    static let groupGap: CGFloat = SettingsDesign.pageGap
    static let gridGap: CGFloat = 8
    static let subscriptionColumns = 2
    static let keyColumns = 3
    static let localColumns = 2
    static let footerSize: CGFloat = 12.5
}
